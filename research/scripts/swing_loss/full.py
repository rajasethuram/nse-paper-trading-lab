import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/twin")
import warnings; warnings.filterwarnings("ignore")
from base import *; import multiprocessing as mp,inspect
W,N=load(); t=o.Tables(*W,N); D=t.dates; T=len(D); G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(D)["ret"].fillna(0).to_numpy(); I=np.full(T,.0516/250)
big=o.Tables.largest
def capped(cap):
    def f(self,k,n=200): u=big(self,k,n); return u[self.close[k,u]<=cap] if cap else u
    return f
V={"live rule, 25%":(.25,0),"20%":(.20,0),"15%":(.15,0),"12%":(.12,0),"10%":(.10,0),"25%, share price up to 7,500":(.25,7500),"25%, up to 5,000":(.25,5000),"25%, up to 15,000":(.25,15000)}
def job(z):
    n,s=z; st,cap=V[n]; o.Tables.largest=capped(cap); return n,s,(o.book(t,s,True,stop=st,gold=G,part=.25,idle=I)+o.book(t,(s+10)%21,True,stop=st,gold=G,part=.25,idle=I))/2
if __name__=="__main__":
    H=np.arange(T)>=o.FIRST+21; d=D[H]; new=d>="2016-07-01"; yr=np.array([x[:4] for x in d]); Z={}
    with mp.get_context("fork").Pool(4) as p:
        for n,s,x in p.imap_unordered(job,[(n,s) for s in range(0,21,3) for n in V]): Z.setdefault(n,[]).append(x[H])
    ann=lambda x:np.prod(1+x)**(252/len(x))-1
    def fall(x): c=np.cumprod(1+x); return (c/np.maximum.accumulate(c)-1).min()
    B=Z["live rule, 25%"]; hy=np.array([x[:4]+("a" if x[5:7]<"07" else "b") for x in d])
    for n in V:
        print(f"{n:30}",*[f"{np.mean([ann(x[w]) for x in Z[n]])*100:.1f}% ({np.mean([ann(x[w])-ann(b[w]) for x,b in zip(Z[n],B)])*100:+.1f}) worst fall {np.mean([fall(x[w]) for x in Z[n]])*100:.0f}% (worst start {min(fall(x[w]) for x in Z[n])*100:.0f}%) worst 1% days {np.mean([np.sort(x[w])[:w.sum()//100].mean() for x in Z[n]])*100:.2f}%" for w in (~new,new)],f"half-years up {np.mean([np.prod(1+x[hy==h])>1 for x in Z[n] for h in np.unique(hy)]):.0%}",sep=" | ")
