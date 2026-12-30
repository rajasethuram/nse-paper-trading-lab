# The momentum swing book: where do its losing trades come from, when do they go wrong, and does cutting them in parts help? Both periods, every 2nd starting day.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from multiprocessing import Pool
db=sys.argv[1]; L=load(db); G=L["G"]; T,n=L["r"].shape; P={}; dates=[str(d)[:10] for d in L["dates"]]
def pick(k):
    if k not in P: u=universe(L,k); P[k]=u[np.argsort(-mom(L,k,u))][:20]
    return P[k]
def one(st): t=[]; x=book(L,pick,st,21,None,trades=t); return x,t
def cut(a):
    """Sell a part when a stock is down x% from its buying price (at the next open), a second part at y%."""
    st,rules=a; r,night,day=L["r"],L["night"],L["day"]; out=np.zeros(T); w=np.zeros(n); cash=1.0; ent=np.zeros(n); stage=np.zeros(n,int); todo={}
    for k in range(FIRST+st,T-1):
        due=(k-FIRST-st)%21==0; tot=w.sum()+cash; w=w/tot; cash/=tot; held=w*night[k+1]
        keep=held.copy()
        if due: want=np.zeros(n); want[pick(k)]=.05; opened=held.sum()+cash; keep=np.minimum(held,np.where(want>0,np.maximum(want*opened,0),0))
        for j,f in todo.items(): keep[j]=min(keep[j],held[j]*(1-f))
        cash+=(held-keep).sum()*(1-C); grown=keep*day[k+1]
        if due:
            val=grown.sum()+cash; buy=np.where(want>0,np.maximum(want*val-grown,0),0); need=buy.sum()*(1+C); f=min(1,cash/need) if need>0 else 0; buy*=f; cash-=buy.sum()*(1+C); new=(buy>0)&(grown<=1e-9); add=(buy>0)&(grown>1e-9); ent[new]=G[k+1][new]; stage[new]=0; grown=grown+buy
        w=grown; out[k+1]=w.sum()+cash-1; todo={}; on=np.flatnonzero(w>1e-9); ls=G[k+1][on]/np.where(ent[on]>0,ent[on],np.inf)-1
        for j,x in zip(on,ls):
            if stage[j]<len(rules) and x<=-rules[stage[j]][0]: todo[j]=rules[stage[j]][1]; stage[j]+=1
    return out
if __name__=="__main__":
    f=FIRST+21; print("=====",db)
    with Pool(3) as q:
        R=q.map(one,range(0,21,2)); X=np.array([a for a,_ in R]); ref=show("no stop",L,X,f)
        t=pd.DataFrame([z for _,b in R for z in b],columns=["b","e","j","ret"]); mk=[]; w5=[]; best=[]
        for b,e,j in zip(t.b,t.e,t.j): u=universe(L,b-1); mk.append((G[e-1,u]/G[b,u]-1).mean()); w5.append(G[min(b+5,e-1),j]/G[b,j]-1); best.append(G[b:e,j].max()/G[b,j]-1)
        t["mk"]=mk; t["w5"]=w5; t["best"]=best; t["own"]=t.ret+2*C-t.mk; l=t[t.ret<=0]; w=t[t.ret>0]; print(f" {len(t)} trades, won {len(w)/len(t)*100:.0f}%: average win {w.ret.mean()*100:+.1f}%, loss {l.ret.mean()*100:+.1f}%"); print(f" losers: market part {l.mk.mean()*100:+.1f}%, the stock itself {l.own.mean()*100:+.1f}%, charges {-2*C*100:.2f}% | market fell during {(l.mk<0).mean()*100:.0f}% of the losers, {(w.mk<0).mean()*100:.0f}% of the winners | lost money from trades of more than 20% loss: {l.ret[l.ret<-.2].sum()/l.ret.sum()*100:.0f}% (they are {(l.ret<-.2).mean()*len(l)/len(t)*100:.0f}% of all trades) | losers that were up 10% or more before: {(l.best>.10).mean()*100:.0f}%")
        for lo,hi in((-1,-.08),(-.08,-.03),(-.03,.03),(.03,.08),(.08,2)): z=t[(t.w5>lo)&(t.w5<=hi)&(t.e-t.b>8)]; rest=(1+z.ret)/(1+z.w5)-1; print(f"   after the first week {lo*100:+.0f} to {hi*100:+.0f}%: {len(z)/len(t)*100:3.0f}% of trades, the rest of the way {rest.mean()*100:+.1f}% ({(rest>0).mean()*100:.0f}% up)")
        for nm,ru in {"half at -10%, rest at -25%":((.10,.5),(.25,1)),"half at -8%, rest at -15%":((.08,.5),(.15,1)),"a third at -10%, a third at -20%":((.10,.34),(.20,.5)),"half at -15%":((.15,.5),),"all at -25% (now)":((.25,1),),"all at -35%":((.35,1),)}.items(): show(nm,L,np.array(q.map(cut,[(s,ru) for s in range(0,21,2)])),f,ref)
