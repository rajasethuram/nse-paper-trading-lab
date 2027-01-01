# Real rivals, minute by minute 2017-2019: the 5 stocks that moved most like ours over the last 120 days. Two of them rise first: buy back?
import os; src=open(os.environ["LAB_TESTS"]+"/early/early.py").read().split('print("-- leave everything at a fixed hour")')[0]; exec(src)
C=ff(Cl.transpose(0,2,1).reshape(-1,Cl.shape[1])).reshape(nd,len(use),-1); O0=Op[:,0,:]; M=C/O0[:,:,None]-1; M=np.where(np.abs(M)<.2,M,np.nan); mkt=np.nanmean(M,1); X=M-mkt[:,None,:]
e=C[:,:,END]; dr=np.full_like(e,np.nan); dr[1:]=e[1:]/e[:-1]-1; dr[np.abs(dr)>.2]=np.nan; dr-=np.nanmean(dr,1)[:,None]; dr=np.nan_to_num(dr)
riv=np.full((nd,4,X.shape[2]),np.nan); two=riv.copy(); cor=[]
for i in range(60,nd):
    w=dr[max(0,i-120):i]; w=w-w.mean(0); sd=w.std(0)+1e-9
    for j in range(4):
        a=order[i,j]; co=(w*w[:,[a]]).mean(0)/sd/sd[a]; co[a]=-9; co[~np.isfinite(X[i,:,0])]=-9; g=np.argsort(-co)[:5]
        if co[g[2]]<.2: continue
        cor.append(co[g].mean()); Y=X[i,g]; riv[i,j]=np.nanmean(Y,0); two[i,j]=np.sort(np.nan_to_num(Y,nan=-9),0)[-2]
has_=np.isfinite(riv[:,:,0]); own=np.stack([X[np.arange(nd),order[:,j]] for j in range(4)],1); print("trades with real rivals:",has_.sum(),"mean link %.2f"%np.mean(cor))
day=riv[:,:,END][has_]; res=base4[:,:,END][has_]; 
for a,b in((-1,-.01),(-.01,0),(0,.01),(.01,1)): m=(day>=a)&(day<b); print(f"  rivals {a*100:.0f}..{b*100:.0f}% against the market by 15:00: {m.sum()} trades avg Rs {res[m].mean():.0f} won {(res[m]>0).mean()*100:.0f}%")
for t,l in((45,"10:00"),(105,"11:00"),(195,"12:30"),(255,"13:30")):
    k=has_&np.isfinite(own[:,:,t]); y=(base4[:,:,END]-base4[:,:,t])[k]; f=(two[:,:,t][k]>.015)&(own[:,:,t][k]<.005); print(f"{l}: two rivals 1.5%+ ahead of the market, ours not: our trade still earned Rs {y[f].mean():.0f} until 15:00 ({f.sum()} trades, won {(y[f]>0).mean()*100:.0f}%), all others {y[~f].mean():.0f} ({(y[~f]>0).mean()*100:.0f}%)")
def leave(cond):
    B0=base4[:,:,END].copy(); c_=cond[:,:,:END]&has_[:,:,None]; hit=c_.any(2); t=np.where(hit,c_.argmax(2),END); return np.where(hit,np.take_along_axis(base4,np.minimum(t+1,END)[:,:,None],2)[:,:,0],B0).sum(1)
for x in(.01,.015,.02,.03): say(f"buy back when two rivals are {x*100:.1f}% ahead",leave(two>x))
for x in(.01,.015,.02): say(f"  the same, only while ours is not yet up",leave((two>x)&(own<.005)))
