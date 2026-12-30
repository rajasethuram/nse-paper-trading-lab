# Twelve ways to improve the momentum swing book, listed before looking. Same prices, charges and fill rules as the live book, 11 start days, both periods.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from multiprocessing import Pool; from tradelab.day_facts import industry
db=sys.argv[1]; L=load(db) if __name__=="__main__" or "resid" in sys.argv[0] or "halves" in sys.argv[0] else None; T,n=L["r"].shape; r_=L["r"]; G=L["G"]; WILD=pd.DataFrame(r_).rolling(126,min_periods=100).std().to_numpy(); IND=industry(); ind=np.array([IND.get(c,"?"+str(i)) for i,c in enumerate(L["cols"])]); U={}; k0=260
def uni(k):
    if k not in U: U[k]=universe(L,k)
    return U[k]
rk=lambda x:pd.Series(x).rank(pct=True).fillna(.5).to_numpy()
def book2(pick,start,cycle=21,top=20,weights=None,trim=True,first=k0,trades=None):
    r,night,day=L["r"],L["night"],L["day"]; out=np.zeros(T); w=np.zeros(n); cash=1.0; turn=0.
    for k in range(first+start,T-1):
        if (k-first-start)%cycle: new=w*(1+r[k+1]); a=new.sum()+cash; out[k+1]=a/(w.sum()+cash)-1; w=new; continue
        tot=w.sum()+cash; w=w/tot; cash=cash/tot; held=w*night[k+1]; opened=held.sum()+cash; held/=opened; cash/=opened
        p=pick(k,np.flatnonzero(w>1e-9)); want=np.zeros(n); want[p]=(1/top if weights is None else weights(k,p))
        if trim: keep=np.minimum(held,want)
        else: keep=np.where(want>0,held,0)
        sold=held-keep; cash+=sold.sum()*(1-C); turn+=sold.sum(); grown=keep*day[k+1]; val=grown.sum()+cash
        if trim: buy=np.maximum(want*val-grown,0); buy=np.where(want>0,buy,0)
        else: fresh=(want>0)&(grown<=0); buy=np.where(fresh,want*val,0)
        need=buy.sum()*(1+C); f=min(1,cash/need) if need>0 else 0; buy*=f; cash-=buy.sum()*(1+C); grown=grown+buy; w=grown; out[k+1]=opened*(w.sum()+cash)-1
    return out,turn/((T-first-start)/250)
def best(u,s,m=20): return u[np.argsort(-s,kind="stable")][:m]
def buffer(n_keep):
    def f(k,held):
        u=uni(k); o=best(u,mom(L,k,u),len(u)); ok=set(o[:n_keep]); stay=[j for j in held if j in ok]; stay=stay[:20]; add=[j for j in o if j not in stay][:20-len(stay)]; return np.array(stay+add,int)
    return f
def limit(m):
    def f(k,held):
        u=uni(k); o=best(u,mom(L,k,u),len(u)); c={}; out=[]
        for j in o:
            if c.get(ind[j],0)<m: out.append(j); c[ind[j]]=c.get(ind[j],0)+1
            if len(out)==20: break
        return np.array(out,int)
    return f
def residual(k,held):
    u=uni(k); x=r_[k-251:k-20][:,u]; m=x.mean(1); mm=m-m.mean(); b=(x*mm[:,None]).sum(0)/(mm**2).sum(); e=x-x.mean(0)-np.outer(mm,b); a=x.mean(0)-b*m.mean(); return best(u,a/(e.std(0)+1e-9))
def within(k,held):
    u=uni(k); m=mom(L,k,u); g=pd.Series(m).groupby(ind[u]); s=m-np.where(g.transform("size").to_numpy()>=4,g.transform("mean").to_numpy(),np.nanmean(m)); return best(u,s)
def three(k,held): u=uni(k); return best(u,rk(mom(L,k,u))+rk(mom(L,k,u,189))+rk(mom(L,k,u,126)))
def nogap(k,held): u=uni(k); return best(u,mom(L,k,u,252,0))
def smooth(k,held): u=uni(k); x=r_[k-251:k-20][:,u]; return best(u,rk(mom(L,k,u))+rk((x>0).mean(0)-(x<0).mean(0)))
def high(k,held): u=uni(k); return best(u,rk(mom(L,k,u))+rk(G[k,u]/G[k-251:k+1][:,u].max(0)))
def risk(k,held): u=uni(k); return best(u,mom(L,k,u)/(WILD[k,u]+1e-9))
plain=lambda k,held: best(uni(k),mom(L,k,uni(k)))
def calmw(k,p): v=1/np.maximum(np.nan_to_num(WILD[k,p],nan=.03),.008); return np.minimum(v/v.sum(),.10)
V={"momentum (now)":(plain,{}),"keep while among the best 40":(buffer(40),{}),"keep while among the best 60":(buffer(60),{}),"less money in wild stocks":(plain,dict(weights=calmw)),"at most 4 of an industry":(limit(4),{}),"at most 2 of an industry":(limit(2),{}),
"strength beyond the market (residual)":(residual,{}),"strength inside its industry":(within,{}),"6, 9 and 12 months together":(three,{}),"last month counted too":(nogap,{}),"steady risers":(smooth,{}),"near the 52-week high":(high,{}),"strength per risk":(risk,{}),
"winners are not trimmed":(plain,dict(trim=False)),"winners not trimmed, keep while in best 40":(buffer(40),dict(trim=False))}
def run(a): nm,s=a; f,k=V[nm]; return book2(f,s,**k)
if __name__=="__main__":
    print("=====",db); ref=None; f1=k0+21
    with Pool(4) as q:
        for nm in V: z=q.map(run,[(nm,s) for s in range(0,21,2)]); X=np.array([a for a,_ in z]); m=show(f"{nm} (turns {np.mean([b for _,b in z]):.1f})",L,X,f1,ref); ref=m if ref is None else ref
