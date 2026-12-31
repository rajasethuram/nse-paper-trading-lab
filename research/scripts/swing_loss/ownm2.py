import warnings; warnings.filterwarnings("ignore")
from base import *
from multiprocessing import Pool
names,cols,D=pickle.load(open(S+"/twin/ownm_names.pkl","rb")); R=pd.read_pickle(S+"/twin/ownm.pkl"); R[["m","t","s"]]=R[["m","t","s"]].astype(int); nm=len(names); NS=len(cols); YRS=range(2009,2027)
def job(a):
    hd,look,need,meas,shr=a; Q=R[R.hd==hd]; out=[]; pers=[]; rng=np.random.default_rng(1)
    for Y in YRS:
        P=Q[(Q.end<Y)&(Q.y>=Y-look)]; N=Q[Q.y==Y]
        def tab(X,v): i=X.s*nm+X.m; n=np.bincount(i,minlength=NS*nm).reshape(NS,nm); w=np.bincount(i,X[v],NS*nm).reshape(NS,nm); w2=np.bincount(i,X[v]**2,NS*nm).reshape(NS,nm); return n,w,w2
        n,w,w2=tab(P,meas); mall=w.sum(0)/np.maximum(n.sum(0),1); mean=w/np.maximum(n,1); sd=np.sqrt(np.maximum(w2/np.maximum(n,1)-mean**2,1e-6))
        sc={"mean":mean,"won":None}["mean"]
        if shr: sc=(w+shr*mall)/(n+shr)                       # careful version: the stock's own record is mixed with the record of all stocks
        sc=np.where(n>=need,sc,-9); best=sc.argmax(1); ok=sc.max(1)>-9
        good=(n>=need); 
        n1,w1,_=tab(N,"ex"); mean1=w1/np.maximum(n1,1); pm=(np.where(good,mean,np.nan)); pm=pm-np.nanmean(pm,1,keepdims=True)-np.nanmean(pm,0,keepdims=True)+np.nanmean(pm); q=good&(n1>=1); fm=np.where(q,mean1,np.nan); fm=fm-np.nanmean(fm,1,keepdims=True); fm=fm-np.nanmean(fm,0,keepdims=True)
        x,y=pm[q],fm[q]; g=np.isfinite(x)&np.isfinite(y); pers.append(np.corrcoef(pd.Series(x[g]).rank(),pd.Series(y[g]).rank())[0,1])
        can=ok[N.s.to_numpy()]; N=N[can]; b=best[N.s.to_numpy()]; allb=np.where(n.sum(0)>300,mall,-9).argmax()
        for nme,sel in (("own best method",N.m.to_numpy()==b),("one best for all",N.m.to_numpy()==allb),("all methods",np.ones(len(N),bool))): 
            z=N[sel]; out.append((Y,nme,len(z),z.ex.mean()*100,z.net.mean()*100,(z.net>0).mean()*100,P[(P.m.to_numpy()==best[P.s.to_numpy()])&ok[P.s.to_numpy()]].ex.mean()*100 if nme[0:3]=="own" else np.nan))
    return a,pd.DataFrame(out,columns=["y","who","n","ex","net","won","past"]),np.array(pers)
if __name__=="__main__":
    J=[(hd,look,need,"ex",shr) for hd in (5,10,20) for look in (3,5,30) for need,shr in ((8,0),(8,30),(20,0))]
    print("hold days | years looked back | min trades | mixing || in the PAST years it was chosen on | NEXT year: own best (net won%) | one best for all | all methods | years above 0 | t | halves | link past-next")
    with Pool(4) as p:
        for (hd,look,need,_,shr),o,per in p.imap(job,J):
            g=o.pivot(index="y",columns="who",values="ex"); a=o[o.who=="own best method"].set_index("y"); e=g["own best method"].dropna(); t=e.mean()/(e.std()/len(e)**.5); d=(g["own best method"]-g["all methods"]).dropna()
            print(f"{hd:2} | {look:2} | {need:2} | {shr:2} || past {a.past.mean():+.2f}% | next {e.mean():+.2f}% (net {a.net.mean():+.2f}%, won {a.won.mean():.0f}%, {a.n.mean():.0f}/yr) | {g['one best for all'].mean():+.2f}% | {g['all methods'].mean():+.2f}% | {(e>0).sum()}/{len(e)} | t {t:+.1f} | {e[e.index<2016].mean():+.2f} {e[e.index>=2016].mean():+.2f} | better than all methods t {d.mean()/(d.std()/len(d)**.5):+.1f} | link {np.nanmean(per):+.3f} (above 0 in {(per>0).sum()}/{len(per)})",flush=True)
