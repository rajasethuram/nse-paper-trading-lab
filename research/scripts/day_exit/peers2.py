# Minute by minute, 2017-2019: the others of the industry start to rise while our short trade is open. Buy back then?
import os; src=open(os.environ["LAB_TESTS"]+"/early/early.py").read().split('print("-- leave everything at a fixed hour")')[0]; exec(src); import json
IND=json.load(open("/home/user/nse-paper-trading-lab/tradelab/industry.json")); ind=np.array([IND.get(x,"?") for x in use]); print({k:int(v) for k,v in pd.Series(ind).value_counts().items()})
C=ff(Cl.transpose(0,2,1).reshape(-1,Cl.shape[1])).reshape(nd,len(use),-1); O0=Op[:,0,:]; M=C/O0[:,:,None]-1; M=np.where(np.abs(M)<.2,M,np.nan); mkt=np.nanmean(M,1)
pe=np.full((nd,4,M.shape[2]),np.nan); top=pe.copy()
for i in range(nd):
    for j in range(4):
        g=np.flatnonzero((ind==ind[order[i,j]])&(np.arange(len(use))!=order[i,j]))
        if len(g)>=2 and ind[order[i,j]]!="?": pe[i,j]=np.nanmean(M[i,g],0)-mkt[i]; top[i,j]=np.nanmax(M[i,g],0)-mkt[i]
own=np.stack([M[np.arange(nd),order[:,j]] for j in range(4)],1); has_=np.isfinite(pe[:,:,0]); print("trades with others of the industry:",has_.sum(),"of",has_.size)
for t,l in((15,"9:30"),(45,"10:00"),(105,"11:00"),(195,"12:30"),(255,"13:30")):
    left=(base4[:,:,END]-base4[:,:,t]); k=has_&np.isfinite(own[:,:,t]); x=pe[:,:,t][k]; y=left[k]; q=np.nanquantile(x,[.2,.8]); tp=top[:,:,t][k]; lag=(tp>.03)&(own[:,:,t][k]-np.broadcast_to(mkt[:,None,t],k.shape)[k]<.005)
    print(f"{l}: what the trade still earns until 15:00: industry weakest fifth Rs {y[x<=q[0]].mean():.0f}, middle {y[(x>q[0])&(x<q[1])].mean():.0f}, strongest {y[x>=q[1]].mean():.0f} (t {T(y[x>=q[1]]):.1f}); one other jumped 3%+ and ours has not yet: {y[lag].mean():.0f} ({lag.sum()} trades)")
def leave(cond):
    X=base4[:,:,END].copy(); c_=cond[:,:,:END]&has_[:,:,None]; hit=c_.any(2); t=np.where(hit,c_.argmax(2),END)
    return np.where(hit,np.take_along_axis(base4,np.minimum(t+1,END)[:,:,None],2)[:,:,0],X).sum(1)
for x in(.005,.01,.015,.02): say(f"buy back when the industry is {x*100:.1f}% better than market",leave(pe>x))
for x in(.02,.03,.05): say(f"buy back when one other is {x*100:.0f}% better",leave(top>x))
ow=own-mkt[:,None,:]
for x in(.02,.03): say(f"one other +{x*100:.0f}% and ours not yet up",leave((top>x)&(ow<.005)))
