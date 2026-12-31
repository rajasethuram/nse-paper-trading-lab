import warnings; warnings.filterwarnings("ignore")
from base import *
raw=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); z=np.load(S+"/twin/lows.npz",allow_pickle=True)
a0=time.time(); cols=np.array(raw[0].columns); D=np.array(raw[0].index).astype(str); r=raw[0].fillna(0).to_numpy(); M=raw[1].to_numpy(); has=np.isfinite(raw[3].to_numpy())
liq=pd.DataFrame(M).rolling(126,min_periods=100).mean().to_numpy(); T=len(D); U=np.zeros(M.shape,bool)
px=raw[3].to_numpy()
for i in range(T):
    if i%21==0:
        x=np.where(np.isfinite(liq[i])&(px[i]>=20),liq[i],-1); u=np.argsort(-x)[:200]; u=u[x[u]>0]; cur=np.zeros(M.shape[1],bool); cur[u]=len(u)>=150
    U[i]=cur
k=U.any(0); cols,r,M,has,U=cols[k],r[:,k],M[:,k],has[:,k],U[:,k]; L=z["low"][:,k].astype(float); H=z["high"][:,k].astype(float); O=(raw[2].to_numpy()/px)[:,k]; del raw
C=np.cumprod(1+r,0); df=lambda x:pd.DataFrame(x); lag=lambda x,n=1:np.vstack([np.full((n,x.shape[1]),np.nan),x[:-n]])
h,l,o=C*H,C*L,C*O; V=np.where(M>0,M/C,np.nan); roll=lambda x,n,f:getattr(df(x).rolling(n,min_periods=int(n*.8)),f)().to_numpy(); ema=lambda x,n:df(x).ewm(span=n,min_periods=n).mean().to_numpy()
c1,o1,h1,l1=lag(C),lag(o),lag(h),lag(l); s20,s50,s200=roll(C,20,"mean"),roll(C,50,"mean"),roll(C,200,"mean"); up=(C>s200)&(s50>s200); v20=lag(roll(V,20,"mean")); body=abs(C-o); rng=h-l+1e-12
def rsi(n):
    d=C-c1; g=df(np.where(d>0,d,0)).ewm(alpha=1/n,min_periods=n).mean(); b=df(np.where(d<0,-d,0)).ewm(alpha=1/n,min_periods=n).mean(); return (100-100/(1+g/(b+1e-12))).to_numpy()
r2,r14=rsi(2),rsi(14); hh=lambda n:lag(roll(h,n,"max")); cross=lambda a,b:(a>b)&(lag(a)<=lag(b)); sd=roll(C,20,"std"); upv=roll(np.where(r>0,V,0),50,"sum")/(roll(np.where(r<0,V,0),50,"sum")+1e-9)
obv=np.cumsum(np.where(np.isfinite(V),V,0)*np.sign(r),0); fall5=C<lag(C,5)*.97; small=roll(h/l,7,"min")
X={ # candles
"C engulfing":(c1<o1)&(C>o)&(C>=o1)&(o<=c1)&fall5,"C hammer":((np.minimum(C,o)-l)>2*body)&((h-np.maximum(C,o))<.3*body+.1*rng)&fall5,
"C morning star":(lag(C,2)<lag(o,2)*.985)&(abs(c1-o1)<.3*(h1-l1))&(C>o)&(C>(lag(C,2)+lag(o,2))/2),"C three green":(C>o)&(c1>o1)&(lag(C,2)>lag(o,2))&(C>c1)&(c1>lag(C,2))&(lag(C,3)<lag(o,3)),
"C big green":(body>.8*rng)&(C>o*1.03),"C inside bar break":(lag(h1)>h1)&(lag(l1)<l1)&(C>lag(h1)),"C doji after fall":(body<.1*rng)&fall5,"C harami":(c1<o1*.98)&(C>o)&(C<o1)&(o>c1)&fall5,"C gap up holds":(o>h1*1.01)&(C>o),
# volume
"V 3x volume, up":(V>3*v20)&(r>.02),"V 20-day high on 2x volume":(C>hh(20))&(V>2*v20),"V OBV 50-day high first":(obv>=roll(obv,50,"max"))&(C<roll(C,50,"max")*.98),"V quiet pullback":up&(C<s20)&(roll(V,5,"mean")<.6*roll(V,50,"mean")),
"V buyers dominate":cross(upv,np.full(upv.shape,1.5)),"V selling climax":(V>3*v20)&(r<-.02)&(C>(h+l)/2),
# trend
"T 20-day high":cross(C,hh(20)),"T 55-day high":cross(C,hh(55)),"T 52-week high":cross(C,hh(250)),"T 20 over 50":cross(s20,s50),"T EMA 9 over 21":cross(ema(C,9),ema(C,21)),"T over 200-day":cross(C,s200),"T narrow day break":(h1/l1<=lag(small)+1e-12)&(C>h1),
# dips
"D RSI2 under 10":up&(r2<10),"D RSI14 back over 30":cross(r14,np.full(r14.shape,30.)),"D lower band":up&cross(s20-2*sd,C),"D three red days":up&(r<0)&(lag(r)<0)&(lag(r,2)<0),"D touch of 20-day":up&(l<=s20)&(C>s20)&(c1>lag(s20))}
names=list(X); cost=o_cost=__import__("tradelab.research_edge",fromlist=["x"]).COST_PER_SIDE*2; cost=cost if cost<.05 else cost/100
mk=np.where(U,r,0).sum(1)/np.maximum(U.sum(1),1); MC=np.cumprod(1+mk); year=np.array([int(x[:4]) for x in D]); print(len(cols),"stocks",T,"days cost",round(cost,4),round(time.time()-a0),"s",flush=True)
rows=[]
for hd in (5,10,20):
    f=np.full(C.shape,np.nan); f[:T-hd-1]=C[1+hd:]/C[1:T-hd]-1; m=np.full(T,np.nan); m[:T-hd-1]=MC[1+hd:]/MC[1:T-hd]-1
    for j,n in enumerate(names):
        s=X[n]&has&U&np.isfinite(f); last=np.full(len(cols),-99)
        t_,s_=np.nonzero(s)                                  # one open trade a stock and method at a time
        keep=np.zeros(len(t_),bool)
        for q in range(len(t_)):
            if t_[q]>last[s_[q]]+hd: keep[q]=True; last[s_[q]]=t_[q]
        t_,s_=t_[keep],s_[keep]; rows.append(np.c_[np.full(len(t_),hd),np.full(len(t_),j),t_,s_,f[t_,s_]-cost,(f[t_,s_]-m[t_])-cost])
R=pd.DataFrame(np.vstack(rows),columns=["hd","m","t","s","net","ex"]); R["y"]=year[R.t.astype(int)]; R["end"]=year[np.minimum((R.t+R.hd+1).astype(int),T-1)]
R["net"]=R.net.clip(-.6,1.5); R["ex"]=R.ex.clip(-.6,1.5); R.to_pickle(S+"/twin/ownm.pkl"); pickle.dump((names,cols,D),open(S+"/twin/ownm_names.pkl","wb")); print(len(R),"trades",round(time.time()-a0),"s")
g=R[R.hd==10].groupby("m"); print(pd.DataFrame({"n":g.size(),"won%":(g.net.apply(lambda x:(x>0).mean())*100).round(0),"net%":(g.net.mean()*100).round(2),"over market%":(g.ex.mean()*100).round(2),"to 2015":(R[(R.hd==10)&(R.y<2016)].groupby("m").ex.mean()*100).round(2),"since":(R[(R.hd==10)&(R.y>=2016)].groupby("m").ex.mean()*100).round(2)}).rename(index=dict(enumerate(names))).to_string())
