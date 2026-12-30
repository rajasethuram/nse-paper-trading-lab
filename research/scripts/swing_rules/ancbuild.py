# Price tables of 2006 to May 2015 from NSE's daily files, splits and bonuses taken out, joined with 2015-2026: about 20 years without a break.
import os,sys,json,glob,io,re,zipfile,pickle,time,sqlite3,numpy as np,pandas as pd; from multiprocessing import Pool; S=__import__("os").environ["LAB_TESTS"]+""; T0=time.time()
def one(p):
    d=os.path.basename(p)[3:11]
    try:
        with zipfile.ZipFile(p) as z: df=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
    except Exception as e: return d,None
    df.columns=[c.strip() for c in df.columns]; df=df[df["SERIES"].str.strip()=="EQ"]; o=pd.DataFrame({"s":df["SYMBOL"].str.strip().to_numpy()})
    for a,b in(("open","OPEN"),("close","CLOSE"),("prev","PREVCLOSE"),("turn","TOTTRDVAL")): o[a]=pd.to_numeric(df[b],errors="coerce").to_numpy(np.float64)
    o["isin"]=df["ISIN"].str.strip().to_numpy() if "ISIN" in df else ""; o["date"]=f"{d[:4]}-{d[4:6]}-{d[6:]}"; return d,o.drop_duplicates("s")
def fac(t):
    t=t.lower(); f=1.0
    if "deb" in t or "preference" in t or "dvr" in t: return None
    m=re.search(r"bon(?:us)?[a-z \-]*?(\d+)\s*:\s*(\d+)",t)
    if m and int(m[1])>0 and int(m[2])>0: f*=int(m[2])/(int(m[1])+int(m[2]))
    m=re.search(r"(?:fv|spl|split|face val|sub-?div)[^\d]*?([\d.]+)\s*/?-?\s*(?:per share)?\s*(?:/-)?\s*to\s*(?:rs\.?|re\.?)?\s*([\d.]+)",t)
    if m:
        x,y=float(m[1].strip(".") or 0),float(m[2].strip(".") or 0)
        if x>0 and 0<y<x: f*=y/x
    return f if f<1 else None
if __name__=="__main__":
    P=sorted(glob.glob(S+"/labanc/raw/*.zip"))
    with Pool(4) as q: R=q.map(one,P,chunksize=16)
    print(len(P),"files, unreadable",[d for d,x in R if x is None][:5]); D=pd.concat([x for _,x in R if x is not None],ignore_index=True); D=D[D.date<"2015-06-01"]; print(len(D),"rows",D.date.min(),D.date.max(),round(time.time()-T0),"s")
    c=sqlite3.connect(f"file:{S}/labold/data/tradelab.sqlite?mode=ro",uri=True); inf={r[0] for r in c.execute("select distinct symbol from daily_bars where isin like 'INF%'")}|set(D.s[D["isin"].astype(str).str.startswith("INF")]); fund=re.compile(r"BEES$|ETF|^LIQUID|^NIFTY|^GOLD(SHARE|BEES|IAM)|^M(50|100)$|^N100$|^QGOLD|^SHARIA|^HNGSNG|^RELGOLD|^KOTAKGOLD|^SBIGETS|^AXISGOLD|^IDBIGOLD|^CRMFGETF|^BSLGOLD|^RELCNX|^INFRABEES|^KOTAKPSU|^PSUBNK|^QNIFTY"); D=D[~D.s.isin(inf)&~D.s.str.contains(fund)]
    A=pd.DataFrame(json.load(open(S+"/labanc/actions.json")),columns=["s","ex","sub","fv"]); A["f"]=A["sub"].map(fac); A=A[A.f.notna()]; A["date"]=pd.to_datetime(A.ex,format="%d-%b-%Y",errors="coerce").dt.strftime("%Y-%m-%d"); A=A.dropna(subset=["date"]).sort_values("f").drop_duplicates(["s","date"]); D=D.merge(A[["s","date","f"]],on=["s","date"],how="left")
    raw=(D.close/D.prev-1).abs(); adj=(D.close/(D.prev*D.f)-1).abs(); use=D.f.notna()&(adj<raw); D.loc[use,"prev"]=D.prev[use]*D.f[use]; D["ret"]=(D.close/D.prev-1).where(D.prev>0).fillna(0); odd=D[D.ret.abs()>.4]; print("splits used",int(use.sum()),"of",len(A),"| moves over 40% without a reason, counted as zero:",len(odd),odd.sort_values("turn",ascending=False).head(12)[["s","date","ret","turn"]].round(2).to_dict("records")); D.loc[D.ret.abs()>.4,"ret"]=0.0
    W=[D.pivot(index="date",columns="s",values=v).sort_index() for v in("ret","turn","open","close")]; print([x.shape for x in W]); X=pickle.load(open(S+"/swhy/wide_all.pkl","rb")); new=set(X[0].columns)
    li=D[D["isin"].astype(str).str.len()==12].drop_duplicates("s",keep="last").set_index("s")["isin"]; q=c.execute("select symbol,isin,min(date) from daily_bars where isin is not null and isin<>'' group by symbol,isin").fetchall(); fw={}
    for s,i,_ in sorted(q,key=lambda r:r[2]): fw.setdefault(i,s)
    J=pickle.load(open(S+"/swhy/wide_labold.pkl","rb"))[0].columns; m={}
    for s in W[0].columns:
        t=s if s in new else fw.get(li.get(s)); m[s]=t if t in new else s
    v=pd.Series(m); dup=set(v[v.duplicated(keep=False)]); m={k:(k if (x in dup and k!=x) else x) for k,x in m.items()}; print("same name",sum(k==x and x in new for k,x in m.items()),"renamed",sum(k!=x for k,x in m.items()),"ended before",sum(x not in new for x in m.values()))
    out=[pd.concat([a.rename(columns=m),b]) for a,b in zip(W,X)]; print([o.shape for o in out],out[0].index.is_monotonic_increasing,out[0].index[0],out[0].index[-1]); pickle.dump(tuple(out),open(S+"/swhy/wide_long.pkl","wb")); print(round(time.time()-T0),"s")
