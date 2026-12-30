# Company results: does the market's first reaction go on for weeks (drift)? Reaction = the stock against the average stock in the 2 sessions that first know the result.
import pickle,glob,json,sys,numpy as np,pandas as pd; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from pit import S,tables,nw
R=[]
for f in glob.glob(S+"/ins/reslist/old_*.json"):
    for x in json.load(open(f)):
        if (x.get("cumulative") or "").startswith("Non"): R.append((x["symbol"],x.get("broadCastDate") or x.get("filingDate"),x.get("toDate"),(x.get("consolidated") or "")=="Consolidated",x.get("xbrl"),x.get("resultDetailedDataLink"),x.get("bank"),x.get("isin")))
for f in glob.glob(S+"/ins/reslist/new_*.json"):
    for x in json.load(open(f)): R.append((x["symbol"],x.get("broadcast_Date"),x.get("qe_Date"),(x.get("consolidated") or "").lower().startswith("consol"),x.get("xbrl"),None,None,None))
L=pd.DataFrame(R,columns=["symbol","when","q","cons","xbrl","html","bank","isin"]); L["when"]=pd.to_datetime(L.when.str.title(),format="mixed",dayfirst=True,errors="coerce"); L["q"]=pd.to_datetime(L.q.str.title(),format="mixed",dayfirst=True,errors="coerce"); L=L[L.when.notna()&L.q.notna()]; L["lag"]=(L.when-L.q).dt.days; L.to_pickle(S+"/ins/list.pkl")
print(len(L),"filings",L.when.min(),L.when.max(),"days after the quarter: middle",L["lag"].median()); E=L[(L["lag"]>3)&(L["lag"]<100)].sort_values("when").drop_duplicates(["symbol","q"]); print(len(E),"first filings of a quarter",E.when.dt.year.value_counts().sort_index().to_dict())
if __name__=="__main__":
    for db in("labold","labroot"):
        ret,days,g,money,rk=tables(db); T,n=g.shape; yr=days.year.to_numpy(); ci={s:i for i,s in enumerate(ret.columns)}; r=ret.fillna(0).to_numpy(); big=np.where(rk<=500,1.0,np.nan); mk=np.nanmean(np.where(rk<=500,np.clip(r,-.3,.3),np.nan),1); mk=np.nan_to_num(mk)
        e=E[E.symbol.isin(ci)]; w=e.when+pd.Timedelta(hours=8.5); d=pd.to_datetime(w.dt.date); i=np.searchsorted(days.values,d.values)      # after 15:30 the next day is the first to know
        c=e.symbol.map(ci).to_numpy(); m=(i>=130)&(i<T-6); i,c=i[m],c[m]; rx=(1+r[i,c])*(1+r[np.minimum(i+1,T-1),c])/((1+mk[i])*(1+mk[np.minimum(i+1,T-1)]))-1
        # days known: decide at the close of i+1, buy at the close of i+2
        k=i+1; ok=(rk[k,c]<=500); print("=====",db,"results of the 500 most traded:",ok.sum())
        for top in(200,500):
            z=rk[k,c]<=top
            for lo,hi in((-1,-.08),(-.08,-.04),(-.04,-.01),(-.01,.01),(.01,.04),(.04,.08),(.08,1)):
                q=z&(rx>lo)&(rx<=hi); s=f"  top {top} first reaction {lo*100:+4.0f} to {hi*100:+4.0f}%: {q.sum():5}"
                for h in(5,10,21,42,63):
                    o=q&(k+1+h<T); f=np.exp(g[np.minimum(k+1+h,T-1),c]-g[np.minimum(k+1,T-1),c])-1; cm=np.r_[0,np.cumsum(np.log1p(mk))]; f=np.clip(f,-.6,1.5)-(np.exp(cm[np.minimum(k+2+h,T)]-cm[np.minimum(k+2,T)])-1); f=f[o]*100; y=yr[k[o]]; mo=pd.Series(f).groupby(days.to_period("M")[k[o]].astype(str)).mean(); s+=f" | {h}d {f.mean():+.2f}% t {mo.mean()/mo.std()*len(mo)**.5:+.1f} y {sum(f[y==u].mean()>0 for u in np.unique(y))}/{len(np.unique(y))}"
                print(s)
