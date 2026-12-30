# how normal is today? 20-year test of the live rule, all start days, and the stock part alone on days when Nifty rises
from base import *
z=np.load(S+"/twin/fifth.npz"); x=np.array([z[f"as now|{s}"] for s in range(21)]); W,N=load(); D=np.array(W[0].index).astype(str); h=np.arange(len(D))>=o.FIRST+21; x=x[:,h]; d=D[h]; new=d>="2016-07"
for n,g in (("20 years",d>""),("since 2016",new)):
    y=x[:,g]; print(n,"| days that lose 1.1% or more:",round((y<=-.011).mean()*100,1),"% = one in",round(1/(y<=-.011).mean()),"| losing days",round((y<0).mean()*100),"% | after a loss of 1.1%+, next 21 days on average",round(np.mean([np.prod(1+y[i,k+1:k+22])-1 for i in range(0,21,5) for k in np.flatnonzero(y[i,:-22]<=-.011)])*100,2),"% against",round(np.mean([np.prod(1+y[i,k+1:k+22])-1 for i in range(0,21,5) for k in range(0,y.shape[1]-22,5)])*100,2),"%")
    m=pd.DataFrame(y.T,index=pd.to_datetime(d[g])).resample("ME").apply(lambda q:(1+q).prod()-1); yy=pd.DataFrame(y.T,index=pd.to_datetime(d[g])).resample("YE").apply(lambda q:(1+q).prod()-1); print("   months in profit",round((m>0).to_numpy().mean()*100),"% , worst month",round(m.to_numpy().min()*100,1),"%, average month",round(m.to_numpy().mean()*100,2),"% | years in profit",round((yy>0).to_numpy().mean()*100),"%")
t=o.Tables(*W,N); n=N.reindex(D).ffill().pct_change().fillna(0).to_numpy(); c=[];q=[]
for s in range(0,21,7):
    for k in range(o.FIRST+s,len(D)-1,21):
        p=t.own(k); y=t.r[k+1:k+22][:,p]; c+=list(y.mean(1)); q+=list(n[k+1:k+22][:len(y)])
c,q=np.array(c),np.array(q); print("stock part loses 2% or more while Nifty rises 0.3% or more:",round(((c<=-.02)&(q>=.003)).mean()*100,2),"% of days"); print("stock part loses 2% or more on any day:",round((c<=-.02).mean()*100,1),"%")
