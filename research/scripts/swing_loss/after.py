import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/twin")
import warnings; warnings.filterwarnings("ignore")
from base import *
W,N=load(); Q=W[0].astype(float); C=(1+Q.fillna(0)).cumprod(); T=W[1].fillna(0).astype(float); D=np.array(C.index).astype(str); print("tables",len(W),C.shape,D[0],D[-1])
F=C; r=Q.to_numpy(); liq=T.rolling(126,min_periods=60).mean(); rank=liq.rank(axis=1,ascending=False).shift(1).to_numpy()
yr=(F.shift(1)/F.shift(251)-1).where(Q.notna().rolling(251).sum().shift(1)>=230); yr=yr.where(pd.DataFrame(rank<=200,index=C.index,columns=C.columns)); st=yr.rank(axis=1,pct=True).to_numpy()
f=F.to_numpy(); n=len(D); H=[5,20,60,250]
med=[np.nanmedian(np.where(rank[i]<=200,r[i],np.nan)) for i in range(n)]; cum=np.cumsum(np.nan_to_num(med))
def events(lo,hi,strong,gap=60):
    m=(r<=lo)&(r>hi)&(rank<=200)&((st>=.8) if strong else np.isfinite(st)); out=[]
    for j in range(m.shape[1]):
        last=-999
        for i in np.flatnonzero(m[:,j]):
            if i-last>=gap: out.append((i,j)); last=i
    return sorted(out)
def show(name,E):
    print("\n",name,len(E),"cases, on",len({i for i,_ in E}),"days, stocks",len({j for _,j in E}))
    for h in H:
        x=np.array([f[i+h,j]/f[i,j]-1 for i,j in E if i+h<n]); 
        if len(x): print(f"  after {h} days n={len(x)}: up {np.mean(x>0):.0%} | median {np.median(x):+.1%} mean {np.mean(x):+.1%} | worst quarter below {np.percentile(x,25):+.1%}, best quarter above {np.percentile(x,75):+.1%} | fell 10%+ more {np.mean(x<-.1):.0%}")
    for h in (20,60,250):
        k=[(i,j) for i,j in E if i+h<n]; b=[np.nanmax(f[i+1:i+h+1,j])>=f[i-1,j] for i,j in k]; low=[np.nanmin(f[i+1:i+h+1,j])<=.9*f[i,j] for i,j in k]
        if k: print(f"  within {h} days: back at the old price {np.mean(b):.0%}, 10% lower at some close {np.mean(low):.0%}")
A=events(-.15,-.35,True); show("strong stocks that fell 15%+ in one day",A)
show("  the same up to 2015",[e for e in A if D[e[0]]<"2016"]); show("  the same since 2016",[e for e in A if D[e[0]]>="2016"])
quiet=[e for e in A if med[e[0]]>-.03]; show("  only on days when the market itself fell less than 3%",quiet)
show("  a fall of 10 to 15%, quiet market",[e for e in events(-.10,-.15,True) if med[e[0]]>-.03])
rng=np.random.default_rng(1); base=[(i,j) for i in range(300,n,5) for j in np.flatnonzero((st[i]>=.8)&np.isfinite(r[i]))]; show("any strong stock on any day (normal)",base)
j=list(C.columns).index("DIVISLAB"); print("check DIVISLAB last 3 days", f[-1,j]/f[-4,j]-1, 12954/12924-1); print([ (str(D[i]),C.columns[j],round(r[i,j]*100)) for i,j in quiet][-14:])
