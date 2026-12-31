import warnings; warnings.filterwarnings("ignore")
from base import *
from multiprocessing import Pool
names,cols,D=pickle.load(open(S+"/twin/ownm_names.pkl","rb")); R=pd.read_pickle(S+"/twin/ownm.pkl"); R[["m","t","s"]]=R[["m","t","s"]].astype(int); nm=len(names); YRS=range(2009,2027)
raw=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); ix=pd.Index(raw[0].columns).get_indexer(cols); r=raw[0].iloc[:,ix].fillna(0).to_numpy(); M=raw[1].iloc[:,ix].to_numpy(); del raw; T=len(D)
C=np.cumprod(1+r,0); lg=np.log(C); V=np.where(M>0,np.log(M),np.nan); df=pd.DataFrame; ro=lambda x,n,f:getattr(df(x).rolling(n,min_periods=int(n*.8)),f)().to_numpy(); lag=lambda x,n:np.vstack([np.full((n,x.shape[1]),np.nan),x[:-n]])
ar=np.abs(r); vol=ro(r,60,"std"); eff=(lg-lag(lg,60))/(ro(ar,60,"sum")+1e-9)                       # how straight the chart runs
burst=ro(V,60,"std")                                                                               # how much its volume jumps
vlink=ro((ar-ro(ar,60,"mean"))*(V-ro(V,60,"mean")),60,"mean")/(vol*burst+1e-9)                      # do its big moves come with big volume: a "volume" stock
turnb=ro(np.sign(r)*np.sign(lag(r,1)),120,"mean")                                                   # do its days follow or oppose the day before
F=dict(vol=vol,eff=eff,burst=burst,vlink=vlink,turnb=turnb,r5=lg-lag(lg,5),r20=lg-lag(lg,20),r120=lg-lag(lg,120),r250=lg-lag(lg,250),high=lg-ro(lg,250,"max"),v5=ro(V,5,"mean")-ro(V,60,"mean"))
rk={k:df(v).where(df(M)>0).rank(axis=1,pct=True).to_numpy(np.float32) for k,v in F.items()}
def job(a):
    kind,hd=a; Q=R[R.hd==hd]; o=[]; f=np.column_stack([rk[k][Q.t,Q.s] for k in F]); Q=Q.assign(**{k:f[:,i] for i,k in enumerate(F)}); Q=Q[np.isfinite(f).all(1)].reset_index(drop=True)
    if kind!="learn":
        keys={"volume or not, trend, wild":("vlink","eff","vol"),"volume bursts, trend, follows or turns":("burst","eff","turnb")}[kind]; b=sum(np.minimum((Q[k]*3).astype(int),2)*3**i for i,k in enumerate(keys)).to_numpy(); c=b*nm+Q.m.to_numpy()
    for Y in YRS:
        p=((Q.end<Y)&(Q.y>=Y-8)).to_numpy(); n=(Q.y==Y).to_numpy()
        if kind!="learn":
            cnt=np.bincount(c[p],minlength=27*nm); w=np.bincount(c[p],Q.ex.to_numpy()[p],27*nm); mall=np.bincount(Q.m.to_numpy()[p],Q.ex.to_numpy()[p],nm)/np.maximum(np.bincount(Q.m.to_numpy()[p],minlength=nm),1)
            sc=((w.reshape(27,nm)+50*mall)/(cnt.reshape(27,nm)+50)); sc[cnt.reshape(27,nm)<50]=-9; best=sc.argmax(1); sel=Q.m.to_numpy()==best[b]; past=Q.ex.to_numpy()[p&sel].mean()*100; z=Q[n&sel]
        else:
            from sklearn.ensemble import HistGradientBoostingRegressor as G
            X=np.column_stack([Q[list(F)].to_numpy(),Q.m.to_numpy()]); i=np.flatnonzero(p); i=np.random.default_rng(Y).choice(i,min(len(i),60000),False); g=G(max_iter=120,learning_rate=.05,max_leaf_nodes=16,min_samples_leaf=300,l2_regularization=5,categorical_features=[X.shape[1]-1]).fit(X[i],Q.ex.to_numpy()[i].clip(-.25,.25))
            pp,pn=g.predict(X[i]),g.predict(X[n]); cut=np.quantile(pp,.9); past=Q.ex.to_numpy()[i][pp>=cut].mean()*100; z=Q[n][pn>=cut]
        o.append((Y,past,z.ex.mean()*100,z.net.mean()*100,(z.net>0).mean()*100,len(z),Q.ex.to_numpy()[n].mean()*100))
    return a,pd.DataFrame(o,columns="y past ex net won n all".split()).set_index("y")
if __name__=="__main__":
    import os; os.environ["OMP_NUM_THREADS"]="1"
    with Pool(4) as p:
        for (k,hd),o in p.imap(job,[(k,hd) for hd in (10,20) for k in ("volume or not, trend, wild","volume bursts, trend, follows or turns","learn")]):
            e=o.ex.dropna(); print(f"{hd} days | {k:40} | past {o.past.mean():+.2f}% | next year {e.mean():+.2f}% over the market (net {o.net.mean():+.2f}%, won {o.won.mean():.0f}%, {o.n.mean():.0f}/yr) all methods {o['all'].mean():+.2f}% | years above 0: {(e>0).sum()}/{len(e)} | t {e.mean()/(e.std()/len(e)**.5):+.1f} | halves {e[e.index<2016].mean():+.2f} {e[e.index>=2016].mean():+.2f}",flush=True)
