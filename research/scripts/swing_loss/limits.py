import sys,time; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/twin")
import warnings; warnings.filterwarnings("ignore")
from base import *; import multiprocessing as mp
W,N=load(); t=o.Tables(*W,N); D=t.dates; T=len(D); V=[.04,.06,.10,.15,.20,.25,0]
def job(z): return z[0],z[1],o.book(t,z[1],True,stop=z[0])
if __name__=="__main__":
    H=np.arange(T)>=o.FIRST+21; d=D[H]; new=d>="2016-07-01"; Z={}
    with mp.get_context("fork").Pool(4) as p:
        for s,k,x in p.imap_unordered(job,[(s,k) for k in (0,5,10,15) for s in V]): Z.setdefault(s,[]).append(x)
    ann=lambda x:np.prod(1+x)**(252/len(x))-1
    def fall(x): c=np.cumprod(1+x); return (c/np.maximum.accumulate(c)-1).min()
    for s in V:
        x=np.mean(Z[s],0)[H]; m=pd.Series(x,index=[a[:7] for a in d]).groupby(level=0).apply(lambda q:np.prod(1+q)-1)
        print(f"sold after -{s:.0%} (Rs {50000*s:,.0f} of 50,000)" if s else "no stop",*[f"{ann(x[w])*100:.1f}% a year, worst fall {fall(x[w])*100:.0f}%" for w in (~new,new)],f"months in profit {np.mean(m>0):.0%}, worst month {m.min():.0%}",sep=" | ")
