# One simulator for all swing questions: sells at the open, buys at the close, all charges, any holding time, any stop, every starting day.
import pickle,numpy as np,pandas as pd,sys; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.research_buy_time import night_and_day; from tradelab.research_edge import COST_PER_SIDE as C
import os; C=C*float(os.environ.get('COSTX','1'))
FIRST=260
def load(db):
    ret,turn,opn,cls=pickle.load(open(f"{S}/swhy/wide_{db}.pkl","rb")); ret=ret.fillna(0); night,day=night_and_day(ret,opn,cls); r=ret.to_numpy(); G=(1+ret).cumprod().to_numpy(); close=cls.to_numpy(); money=turn.rolling(126,min_periods=100).mean().to_numpy(); return dict(r=r,night=night,day=day,G=G,close=close,money=money,dates=np.array(ret.index),cols=list(ret.columns))
def universe(L,k,n=200):
    c,m=L["close"],L["money"]; ok=np.isfinite(c[k])&np.isfinite(c[max(k-252,0)])&(c[k]>=20)&np.isfinite(m[k]); big=np.argsort(-np.where(ok,m[k],-1))[:n]; return big[ok[big]]
def mom(L,k,u,far=252,skip=21): return L["G"][k-skip,u]/L["G"][k-far,u]-1
def book(L,pick,start,cycle=21,stop=None,top=20,trades=None,first=FIRST):
    """pick(k) -> column numbers. Money in equal parts of 1/top; what is not placed stays in cash."""
    r,night,day,G=L["r"],L["night"],L["day"],L["G"]; T,n=r.shape; out=np.zeros(T); w=np.zeros(n); cash=1.0; entry={}; sell=set()
    for k in range(first+start,T-1):
        due=(k-first-start)%cycle==0
        if not due and not sell:
            new=w*(1+r[k+1]); a=new.sum()+cash; out[k+1]=a/(w.sum()+cash)-1; w=new
        else:
            tot=w.sum()+cash; w=w/tot; cash=cash/tot; held=w*night[k+1]; opened=held.sum()+cash; held/=opened; cash/=opened
            if due: want=np.zeros(n); p=pick(k); want[p]=1/top; keep=np.minimum(held,np.where(want>0,want,0)); 
            else: keep=held.copy(); want=None
            for j in sell:
                if want is None or want[j]==0: keep[j]=0
            sold=held-keep; cash+=sold.sum()*(1-C); 
            if trades is not None:
                for j in np.flatnonzero((held>0)&(keep==0)):
                    if j in entry: e,b=entry.pop(j); trades.append((b,k+1,j,G[k,j]*night[k+1,j]/e*(1-C)/(1+C)-1))
            grown=keep*day[k+1]; val=grown.sum()+cash
            if want is not None:
                buy=np.maximum(want*val-grown,0); buy=np.where(want>0,buy,0); need=buy.sum()*(1+C); f=min(1,cash/need) if need>0 else 0; buy*=f; cash-=buy.sum()*(1+C)
                for j in np.flatnonzero((buy>0)&(grown==0)): entry[j]=(G[k+1,j],k+1)
                grown=grown+buy
            w=grown; out[k+1]=opened*(w.sum()+cash)-1; sell=set()
        if stop is not None: sell={j for j in np.flatnonzero(w>0) if j in entry and G[k+1,j]/entry[j][0]-1<=-stop and k+1>entry[j][1]}
    return out
def stats(L,X,first): 
    x=X[:,first:]; y=(np.prod(1+x,1)**(250/x.shape[1])-1)*100; nav=np.cumprod(1+x,1); dd=((nav/np.maximum.accumulate(nav,1)-1).min(1))*100; m=x.mean(0); return y,dd,m
def show(nm,L,X,first,ref=None):
    y,dd,m=stats(L,X,first); yr=np.array([str(d)[:4] for d in L["dates"][first:]]); s=f"{nm:36} {np.median(y):5.1f}% a year (worst start {y.min():5.1f}) fall {np.median(dd):4.0f}% sharpe {m.mean()/m.std()*250**.5:.2f}"
    x=X[:,first:]; 
    for h,t in((21,"month"),(63,"quarter"),(250,"year")): c=np.cumsum(np.log1p(x),1); z=c[:,h:]-c[:,:-h]; s+=f" | {t} up {(z>0).mean()*100:.0f}%"
    if ref is not None: d=m-ref; s+=f" | {d.mean()*250*100:+.1f} pts t {d.mean()/d.std()*len(d)**.5:+.1f} years {sum(d[yr==u].sum()>0 for u in np.unique(yr))}/{len(np.unique(yr))} {[round(float(d[yr==u].sum()*100),1) for u in np.unique(yr)]}"
    print(s,flush=True); return m
