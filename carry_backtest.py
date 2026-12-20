"""Delta-neutral cash-and-carry backtest (long spot, short perp) on BTC and ETH.
Run: python3 fetch_data.py && python3 carry_backtest.py   (writes results.json, tables, PNGs)
Data: BitMEX funding + perp daily OHLC (XBTUSD/ETHUSD), Binance spot daily klines. Daily simulation.
"""
import os, json
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
H = os.path.dirname(os.path.abspath(__file__)); D = H+"/data"
# ---------------- stated assumptions ----------------
FEE = 0.0005          # taker fee 5 bps per leg per trade
SLIP = 0.0002         # slippage 2 bps per leg per trade
MM = 0.005            # maintenance margin 0.5% of short notional (liquidation if equity/notional < MM)
RESET_DAYS = 30       # margin/position re-set to target leverage every 30 days (top-up/withdraw via spot trade)
BT_START = "2020-01-01"
# Approximate USD short rate (opportunity cost of capital), annual, by year. ASSUMPTION from memory, not fetched.
RF = {2019:.021,2020:.004,2021:.001,2022:.02,2023:.051,2024:.05,2025:.042,2026:.038}
CROSH = {"Mar2020":("2020-03-01","2020-03-31"),"May2021":("2021-05-01","2021-05-31"),"Nov2022":("2022-11-01","2022-11-30")}
def load(sym, spot):
    f = pd.read_csv(f"{D}/funding_{sym}.csv"); f["d"]=pd.to_datetime(f.timestamp).dt.tz_localize(None).dt.normalize()
    p = pd.read_csv(f"{D}/perp_{sym}.csv"); p["d"]=pd.to_datetime(p.timestamp).dt.tz_localize(None).dt.normalize()-pd.Timedelta(days=1)
    s = pd.read_csv(f"{D}/spot_{spot}.csv"); s["d"]=pd.to_datetime(s.t,unit="ms")
    df = s.set_index("d")[["close","high"]].rename(columns={"close":"S","high":"Sh"}).join(
         p.set_index("d")[["close","high"]].rename(columns={"close":"P","high":"Ph"}), how="inner")
    df["fund"] = f.groupby("d").fundingRate.sum().reindex(df.index).fillna(0)
    df["rf"] = [RF[y]/365 for y in df.index.year]
    return df.dropna(), f
def simulate(df, lev):
    """Returns daily frame. Capital E; short notional N=E/(1+1/lev): spot N, margin cash N/lev.
    Perp treated as linear USD contract (inverse-contract convexity ignored). Funding = rate*qty*prev perp close."""
    idx=df.index; E=1.0; rows=[]; q=None; c=None; P0=None; last_reset=-999
    for i,d in enumerate(idx):
        r=df.iloc[i]
        if i==0 or i-last_reset>=RESET_DAYS:
            N=E/(1+1/lev); newq=N/r.S
            cost=0.0
            if q is None: cost=2*(FEE+SLIP)*N          # entry: spot buy + perp sell
            else: cost=2*(FEE+SLIP)*abs(newq-q)*r.S     # rebalance both legs
            E-=cost; N=E/(1+1/lev); q=N/r.S; c=N/lev; P0=r.P; last_reset=i; carry_cost=cost
            # equity bookkeeping restarts: spot value + margin equity
            mtm=0.0; fund_acc=0.0
            rows.append(dict(d=d,ret=-carry_cost/(E+carry_cost),fund_ret=0,basis_ret=0,mr_min=c/(q*r.P),liq=False,cost=carry_cost/(E+carry_cost)))
            prev=r; Eprev=E; continue
        Eprev=E
        dS=r.S-prev.S; dP=r.P-prev.P
        fund=r.fund*q*prev.P; spot_pnl=q*dS; perp_pnl=-q*dP
        E+=fund+spot_pnl+perp_pnl
        mtm+=perp_pnl; fund_acc+=fund
        mr=(c+mtm+fund_acc)/(q*r.P)                             # close-based margin ratio
        mr_worst=(c+mtm+(-q*(r.Ph-r.P))+fund_acc)/(q*r.Ph)     # adverse: perp at day high
        rows.append(dict(d=d,ret=(fund+spot_pnl+perp_pnl)/Eprev,fund_ret=fund/Eprev,basis_ret=(spot_pnl+perp_pnl)/Eprev,
                         mr_min=mr_worst,liq=bool(mr_worst<MM),cost=0.0))
        prev=r
    o=pd.DataFrame(rows).set_index("d"); return o
def stats(ret, rf):
    ex=ret-rf; n=len(ret); yrs=n/365
    eq=(1+ret).cumprod()
    return dict(net_APR=float(ret.mean()*365), excess_APR=float(ex.mean()*365), vol=float(ret.std()*np.sqrt(365)),
                sharpe=float(ex.mean()/ret.std()*np.sqrt(365)) if ret.std()>0 else np.nan,
                maxDD=float((eq/eq.cummax()-1).min()), cum=float(eq.iloc[-1]-1))
def walk_forward_filter(daily_fund_apr, ret_series, rf, cost_per_switch):
    """Hold at t only if trailing-21d mean funding APR (through t-1) > threshold. Threshold re-chosen every 90d
    from grid, maximising excess-return Sharpe of the filtered rule over the TRAILING 365d (past only)."""
    grid=[0,.02,.05,.08,.10,.15]
    sig=daily_fund_apr.rolling(21).mean().shift(1)
    idx=ret_series.index; hold=pd.Series(0.0,index=idx); ths=[]
    starts=[i for i in range(0,len(idx),90) if idx[i]>=pd.Timestamp(BT_START)]
    for i in starts:
        lo=max(0,i-365); best=None
        for th in grid:
            h=(sig.iloc[lo:i]>th).astype(float); ex=(ret_series.iloc[lo:i]-rf.iloc[lo:i])*h - cost_per_switch*h.diff().abs().fillna(0)
            sh=ex.mean()/ex.std() if ex.std()>0 else -9
            if best is None or sh>best[0]: best=(sh,th)
        th=best[1]; ths.append((str(idx[i].date()),th))
        hold.iloc[i:i+90]=(sig.iloc[i:i+90]>th).astype(float)
    return hold, ths
res={}; dfs={}; sims={}
for name,sym,spot in [("BTC","XBTUSD","BTCUSDT"),("ETH","ETHUSD","ETHUSDT")]:
    df,f=load(sym,spot); dfs[name]=df
    for lev in (1,2,5):
        sims[(name,lev)]=simulate(df,lev)
def sl(x): return x.loc[BT_START:]
out={"assumptions":dict(fee_bps_per_leg=FEE*1e4,slip_bps_per_leg=SLIP*1e4,maint_margin=MM,reset_days=RESET_DAYS,rf=RF)}
years=range(2020,2027)
for name in ("BTC","ETH"):
    df=sl(dfs[name]); out[name]={"n_days":len(df),"start":str(df.index[0].date()),"end":str(df.index[-1].date())}
    fund_apr=df.fund*365
    out[name]["gross_funding_APR_mean"]=float(fund_apr.mean()); out[name]["gross_funding_APR_median_daily"]=float(fund_apr.median())
    out[name]["pct_days_funding_positive"]=float((df.fund>0).mean()); out[name]["pct_days_funding_exactly_baseline_0.03"]=float((df.fund.round(8)==0.0003).mean())
    fr=pd.read_csv(f"{D}/funding_{'XBTUSD' if name=='BTC' else 'ETHUSD'}.csv"); fr=fr[pd.to_datetime(fr.timestamp).dt.tz_localize(None)>=BT_START].fundingRate.reset_index(drop=True)
    out[name]["funding_autocorr_8h"]={f"lag{k}":float(fr.autocorr(k)) for k in (1,3,21,90)}
    sg=np.sign(fr); out[name]["P(sign_same_as_prev_8h)"]=float((sg==sg.shift(1))[1:].mean())
    out[name]["P(positive|prev positive)"]=float(((fr>0)&(fr.shift(1)>0)).sum()/(fr.shift(1)>0).sum())
    out[name]["P(positive|prev negative)"]=float(((fr>0)&(fr.shift(1)<0)).sum()/(fr.shift(1)<0).sum())
    for lev in (1,2,5):
        s=sl(sims[(name,lev)]); rf=df.rf
        r=s.ret; t={"always_on":stats(r,rf)}
        t["always_on"]["gross_funding_APR_on_capital"]=float(s.fund_ret.mean()*365)
        t["always_on"]["basis_pnl_APR_on_capital"]=float(s.basis_ret.mean()*365); t["always_on"]["basis_daily_vol_ann"]=float(s.basis_ret.std()*np.sqrt(365))
        t["always_on"]["cost_total_pct_capital"]=float(s.cost.sum())
        # walk-forward filter (use full history for trailing window incl 2019)
        sfull=sims[(name,lev)]; dfull=dfs[name]
        hold,ths=walk_forward_filter(dfull.fund*365,sfull.ret,dfull.rf,cost_per_switch=2*(FEE+SLIP)/(1+1/lev))
        hold=sl(hold); sw=hold.diff().abs().fillna(0)
        fret=hold*r - sw*2*(FEE+SLIP)/(1+1/lev)
        # when flat, capital earns rf (idle cash): excess=0 => total ret = rf
        fret_tot=fret+(1-hold)*rf
        t["filtered"]=stats(fret_tot,rf); t["filtered"]["pct_time_invested"]=float(hold.mean()); t["filtered"]["n_switches"]=int(sw.sum()); t["filtered"]["thresholds"]=ths
        t["filtered"]["net_APR_note"]="idle capital earns rf"
        # by-year regime table
        yr={}
        for y in years:
            m=s.index.year==y
            if m.sum()<30: continue
            rr=r[m]; yr[y]=stats(rr,rf[m]); yr[y]["gross_funding_APR"]=float(s.fund_ret[m].mean()*365); yr[y]["mean_funding_APR_rate"]=float(df.fund[m].mean()*365)
            yr[y]["filtered_net_APR"]=float(fret_tot[m].mean()*365); yr[y]["n"]=int(m.sum())
        t["by_year"]=yr
        # crash windows
        cw={}
        for k,(a,b) in CROSH.items():
            w=s.loc[a:b]; dw=df.loc[a:b]
            cw[k]=dict(min_margin_ratio=float(w.mr_min.min()), frac_days_below_10pct=float((w.mr_min<.10).mean()),
                       frac_days_below_20pct=float((w.mr_min<.20).mean()), frac_days_below_50pct=float((w.mr_min<.5).mean()),
                       liquidations=int(w.liq.sum()), carry_return_in_window=float((1+w.ret).prod()-1),
                       spot_move=float(dw.S.iloc[-1]/dw.S.iloc[0]-1), max_abs_basis_pct=float(((dw.P/dw.S-1).abs()).max()),
                       min_funding_apr=float((dw.fund*365).min()))
        t["crash_windows"]=cw
        full=s
        t["all_sample_margin"]=dict(liquidation_days=int(full.liq.sum()), min_margin_ratio=float(full.mr_min.min()),
             frac_days_below_10pct=float((full.mr_min<.10).mean()), frac_days_below_20pct=float((full.mr_min<.20).mean()),
             frac_days_below_50pct=float((full.mr_min<.50).mean()))
        out[name][f"lev{lev}"]=t
        sims[(name,lev,"filt")]=fret_tot
# 50/50 portfolio at 1x and 2x
for lev in (1,2):
    rp=(sl(sims[("BTC",lev)]).ret+sl(sims[("ETH",lev)]).ret)/2; rf=sl(dfs["BTC"]).rf
    fp=(sims[("BTC",lev,"filt")]+sims[("ETH",lev,"filt")])/2
    out.setdefault("BTC_ETH_50_50",{})[f"lev{lev}"]={"always_on":stats(rp,rf),"filtered":stats(fp,rf)}
json.dump(out,open(H+"/results.json","w"),indent=1,default=str)
# ---------------- charts ----------------
plt.rcParams.update({"font.size":9})
fig,ax=plt.subplots(2,1,figsize=(9,7),sharex=True)
for name,col in (("BTC","#1f77b4"),("ETH","#d62728")):
    r=sl(sims[(name,1)]).ret; ax[0].plot((1+r).cumprod(),label=f"{name} always-on 1x",color=col)
    r=sl(sims[(name,2)]).ret; ax[0].plot((1+r).cumprod(),label=f"{name} always-on 2x",color=col,ls="--")
    ax[0].plot((1+sims[(name,1,"filt")]).cumprod(),label=f"{name} filtered 1x",color=col,ls=":")
ax[0].set_title("Cumulative net carry (growth of 1, after fees/slippage, before opportunity cost)"); ax[0].legend(ncol=2); ax[0].grid(alpha=.3)
for name,col in (("BTC","#1f77b4"),("ETH","#d62728")):
    ax[1].plot((sl(dfs[name]).fund*365).rolling(30).mean()*100,label=f"{name} 30d mean funding APR",color=col)
ax[1].axhline(0,color="k",lw=.6); ax[1].set_ylabel("% APR"); ax[1].set_title("BitMEX perp funding rate (annualised, 30-day rolling mean of daily sums)"); ax[1].legend(); ax[1].grid(alpha=.3)
plt.tight_layout(); plt.savefig(H+"/carry_and_funding.png",dpi=130); plt.close()
fig,ax=plt.subplots(figsize=(9,3.8))
for lev,ls in ((1,"-"),(2,"--"),(5,":")):
    s=sl(sims[("BTC",lev)]); ax.plot(s.mr_min.clip(upper=1.2)*100,ls=ls,label=f"BTC {lev}x")
ax.axhline(MM*100,color="r",lw=1); ax.set_ylabel("worst-case margin ratio, %"); ax.set_yscale("log"); ax.set_title("Short-perp margin ratio (intraday-high adverse, 30d reset); red = maintenance"); ax.legend(); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(H+"/margin_ratio.png",dpi=130)
print("done")
