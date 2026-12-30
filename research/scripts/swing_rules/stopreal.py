# The 25% stop costs money in all 10 years. Wider, or put the money into the next best stock at once? Stops are checked at the close, sold at the next open; the new stock is bought at that day's close.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from multiprocessing import Pool
db=sys.argv[1]; L=load(db); G=L["G"]; T,n=L["r"].shape; P={}
def ranked(k):
    if k not in P: u=universe(L,k); P[k]=u[np.argsort(-mom(L,k,u))][:60]
    return P[k]
def one(a):
    st,stop,swap,trail=a; r,night,day=L["r"],L["night"],L["day"]; out=np.zeros(T); w=np.zeros(n); cash=1.0; ent=np.zeros(n); peak=np.zeros(n); go=[]; start=G[0].copy(); worst=0.0; count=0
    for k in range(FIRST+st,T-1):
        due=(k-FIRST-st)%21==0; tot=w.sum()+cash; w=w/tot; cash/=tot; held=w*night[k+1]; keep=held.copy(); want=None
        if due: want=np.zeros(n); want[ranked(k)[:20]]=.05; opened=held.sum()+cash; keep=np.minimum(held,np.where(want>0,want*opened,0))
        elif go:
            keep[go]=0
            if swap: opened=held.sum()+cash; on=set(np.flatnonzero(w>1e-9)); new=[j for j in ranked(k) if j not in on][:len(go)]; want=np.zeros(n); want[new]=.05
        cash+=(held-keep).sum()*(1-C); grown=keep*day[k+1]
        if want is not None:
            val=grown.sum()+cash; buy=np.where(want>0,np.maximum(want*val-grown,0),0); need=buy.sum()*(1+C); f=min(1,cash/need) if need>0 else 0; buy*=f; cash-=buy.sum()*(1+C); new=(buy>0)&(grown<=1e-9); ent[new]=G[k+1][new]; peak[new]=G[k+1][new]; grown=grown+buy
        w=grown; out[k+1]=w.sum()+cash-1; on=np.flatnonzero(w>1e-9); start=(G[k]*night[k+1]) if due else start; peak[on]=np.maximum(peak[on],G[k+1][on]); base=start if trail==2 else peak if trail==1 else ent; ls=G[k+1][on]/base[on]-1; go=[j for j,x in zip(on,ls) if stop and x<=-stop]; count+=len(go); worst=min(worst,(G[k+1][on]/ent[on]-1).min() if len(on) else 0)
    return out,count,worst
if __name__=="__main__":
    f=FIRST+21; ref=None; print("=====",db)
    with Pool(3) as q:
        for nm,(stop,swap,trail) in {"25% since the last decision (now)":(.25,0,2),"no stop":(None,0,0),"35% since the last decision":(.35,0,2),"25% since decision, next best at once":(.25,1,2),"20% since decision, next best at once":(.20,1,2),"15% since the last decision":(.15,0,2),"35% below buying price":(.35,0,0)}.items():
            R=q.map(one,[(s,stop,swap,trail) for s in range(0,21,2)]); m=show(nm,L,np.array([x for x,_,_ in R]),f,ref); ref=m if ref is None else ref; print(f"      stops hit in a year: {np.mean([c for _,c,_ in R])/((T-f)/250):.1f}, worst open loss {min(w for _,_,w in R)*100:.0f}%")
