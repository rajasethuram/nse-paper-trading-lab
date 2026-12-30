# low and high of every day as a share of that day's close, in the same tables as the 20-year prices (matched by the day's turnover)
import sys,os,glob,io,zipfile,sqlite3,pickle,time; S=__import__("os").environ["LAB_TESTS"]+""
import numpy as np,pandas as pd
from multiprocessing import Pool
def one(p):
    d=os.path.basename(p)[3:11]
    try:
        with zipfile.ZipFile(p) as z: df=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
    except Exception: return None
    df.columns=[c.strip() for c in df.columns]; df=df[df["SERIES"].str.strip()=="EQ"]; g=lambda c:pd.to_numeric(df[c],errors="coerce").to_numpy(float)
    return f"{d[:4]}-{d[4:6]}-{d[6:]}",g("TOTTRDVAL"),g("LOW")/g("CLOSE"),g("HIGH")/g("CLOSE"),g("OPEN")/g("CLOSE")
if __name__=="__main__":
    a=time.time(); W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); dates=[str(x) for x in W[0].index]; M=W[1].to_numpy(); day={}
    with Pool(4) as q:
        for x in q.imap_unordered(one,sorted(glob.glob(S+"/labanc/raw/*.zip")),chunksize=32):
            if x and x[0]<"2015-06-01": day[x[0]]=x[1:]
    print(len(day),"old files",round(time.time()-a),"s",flush=True)
    for f,lo,hi in ((S+"/labold/data/tradelab.sqlite","2015-06-01","2019-12-31"),(S+"/labroot/data/tradelab.sqlite","2020-01-01","2026-12-31")):
        c=sqlite3.connect(f"file:{f}?mode=ro",uri=True); df=pd.read_sql("select date,turnover t,low l,high h,open o,close c from daily_bars where date between ? and ? and close>0",c,params=(lo,hi))
        for d,g in df.groupby("date"): day[d]=(g.t.to_numpy(float),(g.l/g.c).to_numpy(),(g.h/g.c).to_numpy(),(g.o/g.c).to_numpy())
        print(f[-40:],len(day),round(time.time()-a),"s",flush=True)
    L=np.full(M.shape,np.nan,np.float32); H=L.copy(); O=L.copy(); miss=0; tot=0
    for i,d in enumerate(dates):
        if d not in day: miss+=1; continue
        t,l,h,o=day[d]; k=np.argsort(t); t=t[k]; v=M[i]; ok=np.flatnonzero(np.isfinite(v)&(v>0)); p=np.clip(np.searchsorted(t,v[ok]),0,len(t)-1); p2=np.clip(p-1,0,len(t)-1); p=np.where(np.abs(t[p2]-v[ok])<np.abs(t[p]-v[ok]),p2,p); good=np.abs(t[p]-v[ok])<=1e-6*np.maximum(v[ok],1); tot+=len(ok); j=ok[good]; p=k[p[good]]; L[i,j]=l[p]; H[i,j]=h[p]; O[i,j]=o[p]
    print("days without a file",miss,"| matched",round(np.isfinite(L).sum()/max(tot,1)*100,2),"%"); chk=(W[2]/W[3]).to_numpy(); q=np.isfinite(chk)&np.isfinite(O); print("same open/close as the tables:",round((np.abs(chk-O)[q]<1e-4).mean()*100,2),"% of",q.sum(),"| finite in the tables",round(np.isfinite(L).sum()/np.isfinite(M).sum()*100,1),"%"); np.savez_compressed(S+"/twin/lows.npz",low=L,high=H); print(round(time.time()-a),"s")
