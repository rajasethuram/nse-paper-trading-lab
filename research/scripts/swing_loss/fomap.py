# which of our columns have futures, month by month (raw names of the day are matched by the day's turnover)
import sys,os,glob,io,zipfile,sqlite3,pickle; S=__import__("os").environ["LAB_TESTS"]+""
import numpy as np,pandas as pd
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); idx=[str(x)[:10] for x in W[1].index]; cols=np.array(W[1].columns); M=W[1].to_numpy(); out={}; n=[]
A=sqlite3.connect(f"file:{S}/labold/data/tradelab.sqlite?mode=ro",uri=True); B=sqlite3.connect(f"file:{S}/labroot/data/tradelab.sqlite?mode=ro",uri=True)
for p in sorted(glob.glob(S+"/twin/fo_raw/*.zip")):
    d=os.path.basename(p)[:10]
    try:
        with zipfile.ZipFile(p) as z: f=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
    except Exception as e: n.append(d); continue
    f.columns=[c.strip() for c in f.columns]
    s=set(f[f["FinInstrmTp"]=="STF"]["TckrSymb"].str.strip()) if "FinInstrmTp" in f else set(f[f["INSTRUMENT"].str.strip()=="FUTSTK"]["SYMBOL"].str.strip())
    if d<"2015-06-01":
        with zipfile.ZipFile(f"{S}/labanc/raw/cm_{d.replace('-','')}.zip") as z: c=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
        c.columns=[x.strip() for x in c.columns]; c=c[c["SERIES"].str.strip()=="EQ"]; sy=c["SYMBOL"].str.strip().to_numpy(); t=pd.to_numeric(c["TOTTRDVAL"]).to_numpy(float)
    else:
        q=(A if d<"2020-01-01" else B).execute("select symbol,turnover from daily_bars where date=? and close>0",(d,)).fetchall(); sy=np.array([x[0] for x in q]); t=np.array([x[1] or 0 for x in q],float)
    k=np.argsort(t); t,sy=t[k],sy[k]; v=M[idx.index(d)]; ok=np.flatnonzero(np.isfinite(v)&(v>0)); j=np.clip(np.searchsorted(t,v[ok]),0,len(t)-1); j2=np.clip(j-1,0,len(t)-1); j=np.where(np.abs(t[j2]-v[ok])<np.abs(t[j]-v[ok]),j2,j); good=np.abs(t[j]-v[ok])<=1e-6*np.maximum(v[ok],1)
    out[d]=sorted(cols[ok[good]][np.isin(sy[j[good]],list(s))]); n+= [f"{d}:{len(s)}->{len(out[d])}"] if len(out)%30==1 else []
print(n); pickle.dump(out,open(S+"/twin/fo.pkl","wb")); print(len(out),"months")
