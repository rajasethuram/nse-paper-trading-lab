import warnings; warnings.filterwarnings("ignore")
from base import *
names,cols,D=pickle.load(open(S+"/twin/ownm_names.pkl","rb")); R=pd.read_pickle(S+"/twin/ownm.pkl"); R[["m","t","s"]]=R[["m","t","s"]].astype(int); nm=len(names); NS=len(cols)
raw=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); ix=pd.Index(raw[0].columns).get_indexer(cols); r=raw[0].iloc[:,ix].fillna(0).to_numpy(); M=raw[1].iloc[:,ix].to_numpy(); px=raw[3].iloc[:,ix].to_numpy(); del raw; T=len(D); yr=np.array([int(x[:4]) for x in D])
liq=pd.DataFrame(M).rolling(126,min_periods=100).mean().to_numpy(); C=np.cumprod(1+r,0); hd=20; cost=.0045
top=np.zeros(C.shape,bool); U=np.zeros(C.shape,bool)
for i in range(252,T):
    if i%21==0: x=np.where(np.isfinite(liq[i])&(px[i]>=20)&np.isfinite(px[i-251]),liq[i],-1); u=np.argsort(-x)[:200]; u=u[x[u]>0]
    if i<273: continue
    U[i,u]=True
    if len(u)>=150: a,_=o.score(r[i-251:i+1][:,u]); top[i,u[np.argsort(-a)[:20]]]=True
mk=np.where(U,r,0).sum(1)/np.maximum(U.sum(1),1); MC=np.cumprod(1+mk); f=np.full(C.shape,np.nan); f[:T-hd-1]=C[1+hd:]/C[1:T-hd]-1; m=np.full(T,np.nan); m[:T-hd-1]=MC[1+hd:]/MC[1:T-hd]-1; ex=f-m[:,None]-cost
def say(n,mask):
    t,s=np.nonzero(mask&np.isfinite(ex)); v=pd.Series(ex[t,s].clip(-.6,1.5)*100); g=v.groupby(yr[t]).mean(); g=g[(g.index>=2009)&(g.index<=2026)]; k=pd.Series(f[t,s]-cost).clip(-.6,1.5)
    print(f"{n:62} {len(v)/18:6.0f}/yr | {g.mean():+.2f}% over the market | net {k.mean()*100:+.2f}% won {(k>0).mean():.0%} | {(g>0).sum()}/{len(g)} | t {g.mean()/(g.std()/len(g)**.5):+.1f} | halves {g[g.index<2016].mean():+.2f} {g[g.index>=2016].mean():+.2f}",flush=True)
first=yr>=2009; say("control: our 20 stocks, any day",top&first[:,None]); say("control: all 200, any day",U&first[:,None])
Q=R[R.hd==hd]; own=np.zeros(C.shape,bool); anys=np.zeros(C.shape,bool); anys[Q.t,Q.s]=True
for Y in range(2009,2027):
    P=Q[Q.end<Y]; i=P.s*nm+P.m; n=np.bincount(i,minlength=NS*nm).reshape(NS,nm); w=np.bincount(i,P.ex,NS*nm).reshape(NS,nm); mall=w.sum(0)/np.maximum(n.sum(0),1); sc=np.where(n>=5,(w+30*mall)/(n+30),-9); b=sc.argmax(1); N=Q[Q.y==Y]; z=N[(N.m.to_numpy()==b[N.s])&(sc.max(1)[N.s]>-9)]; own[z.t,z.s]=True
say("our 20 stocks, on a signal of the stock's own best method",top&own); say("our 20 stocks, on any of the 27 signals",top&anys&first[:,None]); say("our 20 stocks, on a day without any signal",top&~anys&first[:,None])
for kind in "CVTD":
    a=np.zeros(C.shape,bool); q=Q[Q.m.isin([j for j,x in enumerate(names) if x[0]==kind])]; a[q.t,q.s]=True; say("our 20 stocks, on a signal of kind "+{"C":"candles","V":"volume","T":"breakout/trend","D":"dip"}[kind],top&a&first[:,None])
