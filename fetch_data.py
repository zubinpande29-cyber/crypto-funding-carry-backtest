"""Fetch public keyless data via curl (Binance/Bybit are geo-blocked from this machine).
Funding + perp prices: BitMEX (XBTUSD, ETHUSD perps). Spot: Binance public market-data mirror data-api.binance.vision."""
import subprocess, json, time, os, sys
import pandas as pd
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(D, exist_ok=True)
def get(url):
    for i in range(4):
        r = subprocess.run(["curl","-s","--max-time","30",url],capture_output=True,text=True)
        try: return json.loads(r.stdout)
        except Exception: time.sleep(5)
    raise RuntimeError("fetch failed "+url)
START = "2019-01-01T00:00:00.000Z"; START_MS = 1546300800000
def bitmex(path, sym, extra=""):
    out=[]; start=0
    while True:
        j=get(f"https://www.bitmex.com/api/v1/{path}?symbol={sym}&count=500&start={start}&startTime={START}{extra}")
        if not j: break
        out+=j; start+=len(j)
        if len(j)<500: break
        time.sleep(2.2)
    return out
for sym,spot in [("XBTUSD","BTCUSDT"),("ETHUSD","ETHUSDT")]:
    f=pd.DataFrame(bitmex("funding",sym)); f.to_csv(f"{D}/funding_{sym}.csv",index=False)
    p=pd.DataFrame(bitmex("trade/bucketed",sym,"&binSize=1d&partial=false")); p.to_csv(f"{D}/perp_{sym}.csv",index=False)
    rows=[]; t=START_MS
    while True:
        j=get(f"https://data-api.binance.vision/api/v3/klines?symbol={spot}&interval=1d&startTime={t}&limit=1000")
        if not j: break
        rows+=j; t=j[-1][0]+86400000
        if len(j)<1000: break
    s=pd.DataFrame(rows).iloc[:,:6]; s.columns=["t","open","high","low","close","vol"]; s.to_csv(f"{D}/spot_{spot}.csv",index=False)
    print(sym,len(f),len(p),len(s), f.timestamp.iloc[0], f.timestamp.iloc[-1], p.timestamp.iloc[0], p.timestamp.iloc[-1])
