# NSE's daily price files of 2006 to May 2015: years no test has seen (the crash of 2008 included). Only the cash market. 404 = holiday.
import os,sys,time; S=__import__("os").environ["LAB_TESTS"]+""; from datetime import date,timedelta; from concurrent.futures import ThreadPoolExecutor; import httpx
HD={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36","Accept":"*/*","Accept-Encoding":"identity","Referer":"https://www.nseindia.com/"}; T0=time.time(); c=httpx.Client(headers=HD,timeout=25)
def one(d):
    p=f"{S}/labanc/raw/cm_{d:%Y%m%d}.zip"
    if os.path.exists(p): return "ok"
    m=f"{d:%b}".upper(); u=f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{d.year}/{m}/cm{d:%d}{m}{d.year}bhav.csv.zip"
    for i in range(5):
        try:
            r=c.get(u)
            if r.status_code==404: return "holiday"
            if r.status_code==200 and r.content[:2]==b"PK": open(p,"wb").write(r.content); return "ok"
        except Exception: pass
        time.sleep(1+2*i)
    print(d,"failed",flush=True); return "failed"
D=[date(2015,6,5)-timedelta(days=i) for i in range((date(2015,6,5)-date(2006,1,1)).days)]; D=[d for d in D if d.weekday()<5]; n={"ok":0,"holiday":0,"failed":0}
with ThreadPoolExecutor(4) as ex:
    for i,r in enumerate(ex.map(one,D)):
        n[r]+=1
        if i%100==99: print(D[i],n,round(time.time()-T0),"s",flush=True)
print("done",n,round(time.time()-T0),"s",flush=True)
