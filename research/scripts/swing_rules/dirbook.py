# A swing book of its own: buy what the company's own directors buy. Known in the evening, bought at the next close, sold at the open after H sessions. Ten equal places, the largest purchase first.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from pit import D,K,event
db=sys.argv[1]; L=load(db); r,night,day,G=L["r"],L["night"],L["day"],L["G"]; T,n=r.shape; days=pd.to_datetime(L["dates"]); m=L["money"]; c=L["close"]; ok=np.isfinite(c)&(c>=20)&np.isfinite(m); rk=pd.DataFrame(np.where(ok,m,np.nan)).rank(axis=1,ascending=False).to_numpy(); F0=FIRST+21; yr=np.array([str(d)[:4] for d in L["dates"][F0:]]); P={}
def pick(k):
    if k not in P: u=universe(L,k); P[k]=u[np.argsort(-mom(L,k,u))][:20]
    return P[k]
M=np.mean([book(L,pick,s) for s in range(0,21,3)],0)
mk=np.zeros(T)
for k in range(130,T-1): u=np.flatnonzero(rk[k]<=500); mk[k+1]=np.clip(r[k+1,u],-.3,.3).mean()
roll=lambda x,w:pd.DataFrame(x).rolling(w,min_periods=1).sum().to_numpy()
def run(v,need,H,slots,top,calm=None,trades=None):
    w=np.zeros(n); cash=1.0; left=np.zeros(n,int); out=np.zeros(T); ent=np.zeros(n); b=np.zeros(n,int); used=[]
    for k in range(FIRST,T-1):
        tot=w.sum()+cash; w=w/tot; cash/=tot; sell=(w>0)&(left<=0); held=w*night[k+1]; cash+=held[sell].sum()*(1-C)
        if trades is not None:
            for j in np.flatnonzero(sell): trades.append((b[j],k+1,j,G[k,j]*night[k+1,j]/ent[j]*(1-C)/(1+C)-1))
        held[sell]=0; grown=held*day[k+1]; val=grown.sum()+cash
        new=np.flatnonzero((v[k]>=need)&(rk[k]<=top)); left[new[w[new]>0]]=H; new=new[(grown[new]==0)]; new=new[np.argsort(-v[k,new])][:max(0,slots-int((grown>0).sum()))]
        if calm is not None and not calm[k]: new=new[:0]
        for j in new:
            x=min(val/slots,cash/(1+C)); 
            if x<=val/slots*.2: break
            grown[j]=x; cash-=x*(1+C); left[j]=H+1; ent[j]=G[k+1,j]; b[j]=k+1
        left[grown>0]-=1; w=grown; out[k+1]=w.sum()+cash-1; used.append((w>0).sum()/slots)
    return out,np.mean(used)
def line(nm,x,used,t):
    y=x[F0:]; e=y-mk[F0:]; nav=np.cumprod(1+y); mo=pd.Series(np.log1p(y)).rolling(21).sum().dropna(); t=np.array(t); w=t[t>0]; l=t[t<=0]; mm=M[F0:]; mix=(y+mm)/2
    print(f"{nm:44} {(nav[-1]**(250/len(y))-1)*100:5.1f}% a year, money used {used*100:3.0f}%, fall {(nav/np.maximum.accumulate(nav)-1).min()*100:.0f}%, sharpe {y.mean()/y.std()*250**.5:.2f}, months up {(mo>0).mean()*100:.0f}% | {len(t)} trades, won {len(w)/max(len(t),1)*100:.0f}%, {t.mean()*100:+.2f}% each, win/loss {-w.mean()/l.mean():.2f} | with momentum half and half: sharpe {mix.mean()/mix.std()*250**.5:.2f} (momentum {mm.mean()/mm.std()*250**.5:.2f}) | years {[round(float((np.prod(1+y[yr==u])-1)*100)) for u in np.unique(yr)]}",flush=True)
print("=====",db,"market (500 stocks) years",[round(float((np.prod(1+mk[F0:][yr==u])-1)*100)) for u in np.unique(yr)],"momentum",[round(float((np.prod(1+M[F0:][yr==u])-1)*100)) for u in np.unique(yr)])
one=event(days,L["cols"],K["director buys"]); wk=roll(one,5); mo=roll(one,21)
for nm,v,need,H,sl,top in(("today >= 10 lakh, 21 days, 10 places",one,1e6,21,10,500),("5 days >= 10 lakh, 21 days, 10 places",wk,1e6,21,10,500),("month >= 10 lakh, 21 days, 10 places",mo,1e6,21,10,500),("month >= 10 lakh, 21 days, 20 places",mo,1e6,21,20,500),("month >= 50 lakh, 21 days, 10 places",mo,5e6,21,10,500),("5 days >= 10 lakh, 42 days, 10 places",wk,1e6,42,10,500),("5 days >= 10 lakh, 10 days, 10 places",wk,1e6,10,10,500),("5 days >= 10 lakh, 21 days, 5 places, top 200",wk,1e6,21,5,200)):
    t=[]; x,u=run(v,need,H,sl,top,None,t); line(nm,x,u,[z[3] for z in t])
