# the exact first day in futures of every stock that entered between two month starts
import sys,os,io,zipfile,sqlite3,pickle,subprocess,threading,time,concurrent.futures as cf; S=__import__("os").environ["LAB_TESTS"]+""
import numpy as np,pandas as pd
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); idx=[str(x)[:10] for x in W[1].index]; cols=np.array(W[1].columns); M=W[1].to_numpy(); fo=pickle.load(open(S+"/twin/fo.pkl","rb")); days=sorted(fo)
MO="JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(); lock=threading.Lock(); have={}; bad=[]
def url(d):
    y,m,x=d.split("-")
    return f"https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{y}{m}{x}_F_0000.csv.zip" if d>="2024-07-08" else f"https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{y}/{MO[int(m)-1]}/fo{x}{MO[int(m)-1]}{y}bhav.csv.zip"
def names(d):
    if d in have: return have[d]
    p=f"{S}/twin/fo_raw/{d}.zip"; p=p if os.path.exists(p) else f"{S}/twin/fo_raw2/{d}.zip"
    for _ in range(3):
        if os.path.exists(p) and os.path.getsize(p)>2000: break
        subprocess.run(["curl","-s","-m","40","-A","Mozilla/5.0","-o",p,url(d)])
    try:
        with zipfile.ZipFile(p) as z: f=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str,usecols=lambda c:c.strip() in ("FinInstrmTp","TckrSymb","INSTRUMENT","SYMBOL"))
        f.columns=[c.strip() for c in f.columns]; s=set(f[f["FinInstrmTp"]=="STF"]["TckrSymb"].str.strip()) if "FinInstrmTp" in f else set(f[f["INSTRUMENT"].str.strip()=="FUTSTK"]["SYMBOL"].str.strip())
    except Exception as e: bad.append(d); s=None
    have[d]=s; return s
def raw(d,want):
    A=sqlite3.connect(f"file:{S}/lab{'old' if d<'2020-01-01' else 'root'}/data/tradelab.sqlite?mode=ro",uri=True)
    if d<"2015-06-01":
        with zipfile.ZipFile(f"{S}/labanc/raw/cm_{d.replace('-','')}.zip") as z: c=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
        c.columns=[x.strip() for x in c.columns]; c=c[c["SERIES"].str.strip()=="EQ"]; sy=c["SYMBOL"].str.strip().to_numpy(); t=pd.to_numeric(c["TOTTRDVAL"]).to_numpy(float)
    else:
        q=A.execute("select symbol,turnover from daily_bars where date=? and close>0",(d,)).fetchall(); sy=np.array([x[0] for x in q]); t=np.array([x[1] or 0 for x in q],float)
    v=M[idx.index(d)]; out={}
    for w in want:
        x=v[np.flatnonzero(cols==w)[0]]; j=int(np.argmin(np.abs(t-x))); out[w]=str(sy[j])
    return out
def group(z):
    a,b,new=z; r=raw(b,new); D=idx[idx.index(a):idx.index(b)+1]; out=[]
    for w in new:
        lo,hi=0,len(D)-1                                             # not there at lo, there at hi
        while hi-lo>1:
            m=(lo+hi)//2; s=names(D[m])
            if s is None: m2=m+1 if m+1<hi else m-1; s=names(D[m2]) if lo<m2<hi else None; m=m2 if s is not None else m
            if s is None: break
            if r[w] in s: hi=m
            else: lo=m
        out.append((w,r[w],D[hi],D[lo]))
    return out
if __name__=="__main__":
    a0=time.time(); iv=[(a,b,sorted(set(fo[b])-set(fo[a]))) for a,b in zip(days,days[1:]) if set(fo[b])-set(fo[a])]
    with cf.ThreadPoolExecutor(8) as e: R=[x for g in e.map(group,iv) for x in g]
    pickle.dump(R,open(S+"/twin/fostart.pkl","wb")); u=sorted({x[2] for x in R}); print("done",len(R),"starts on",len(u),"days; files failed",len(set(bad)),"not exact",sum(idx.index(x[2])-idx.index(x[3])>1 for x in R),round(time.time()-a0),"s"); print(u[-12:])
