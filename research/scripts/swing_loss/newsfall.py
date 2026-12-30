import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/twin")
import warnings,sqlite3; warnings.filterwarnings("ignore")
from base import *
from tradelab import day_facts
W,N=load("2015-12-01"); Q=W[0].astype(float); T=W[1].fillna(0).astype(float); D=np.array(Q.index).astype(str); C=(1+Q.fillna(0)).cumprod().to_numpy(); r=Q.to_numpy(); n=len(D); cols=list(Q.columns)
rk=T.rolling(126,min_periods=60).mean().rank(axis=1,ascending=False).shift(1).to_numpy(); med=np.array([np.nanmedian(np.where(rk[i]<=200,r[i],np.nan)) if (rk[i]<=200).any() else 0 for i in range(n)])
S=__import__("os").environ["LAB_TESTS"]+""; A={}
for p in ("labold","labroot"):
    c=sqlite3.connect(f"file:{S}/{p}/data/tradelab.sqlite?mode=ro",uri=True)
    for at,s,k,b in c.execute("select at,symbol,kind,bad from announcements where kind not in ('routine','meets','query')"): A.setdefault(s,[]).append((at,k,b))
g=day_facts.industry(); ind=np.array([g.get(c) or "" for c in cols]); E=[]
for i in range(130,n-1):
    for j in np.flatnonzero((r[i]<=-.10)&(r[i]>-.35)&(rk[i]<=200)):
        if med[i]<=-.03: continue
        x=[a for a in A.get(cols[j],[]) if D[i-1]+" 15:30"<a[0]<=D[i]+" 15:30"]; same=(ind==ind[j])&(rk[i]<=500)&np.isfinite(r[i]); same[j]=False
        E.append((i,j,bool(x),any(a[2] for a in x),np.nanmean(r[i][same])-med[i] if ind[j] and same.sum()>=3 else np.nan,{a[1] for a in x}))
def show(name,X):
    print(name,len(X),"cases")
    for lo,hi,t in ((0,"2021-06-30","16-21"),("2021-07-01",9,"21-26"),(0,9,"all  ")):
        Y=[e for e in X if (lo==0 or D[e[0]]>=lo) and (hi==9 or D[e[0]]<=hi)]; o=[]
        for h in (5,20,60):
            z=np.array([C[e[0]+h,e[1]]/C[e[0],e[1]]-1 for e in Y if e[0]+h<n]); mk=np.array([np.nanmean(C[e[0]+h][rk[e[0]]<=200]/C[e[0]][rk[e[0]]<=200])-1 for e in Y if e[0]+h<n])
            if len(z)>5: x=z-mk; o.append(f"{h}d: up {np.mean(z>0):.0%} median {np.median(z)*100:+.1f}% against market {x.mean()*100:+.1f}% t={x.mean()/x.std(ddof=1)*len(x)**.5:+.1f}")
        k=[e for e in Y if e[0]+60<n]; b=np.mean([C[e[0]+1:e[0]+61,e[1]].max()>=C[e[0]-1,e[1]] for e in k]) if k else 0
        print("  ",t,len(Y)," | ".join(o),f"| old price within 60d {b:.0%}")
show("every fall of 10%+ on a calm day",E); show("with company news",[e for e in E if e[2]]); show("without company news",[e for e in E if not e[2]])
show("with results",[e for e in E if "results" in e[5]]); show("news with bad words",[e for e in E if e[3]])
show("its sector fell too (0.5%+ more than the market)",[e for e in E if e[4]<=-.005]); show("alone, sector fine",[e for e in E if e[4]>-.005])
show("no news AND fall of 15%+",[e for e in E if not e[2] and r[e[0],e[1]]<=-.15]); show("news AND fall of 15%+",[e for e in E if e[2] and r[e[0],e[1]]<=-.15])
