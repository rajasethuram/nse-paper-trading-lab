# Swing trades of 1, 2 and 3 weeks with ideas of their own, on 20 years. Same book, same brakes, charges and stop as the new rule; only the list and the holding time change.
import sys,pickle,numpy as np,pandas as pd; from multiprocessing import Pool; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif); d=t.dates; P=(("2007-02-15","2016-06-30"),("2016-07-01","2026-12-28"))
def parts(k,u,n=o.YEAR):
    """Each stock's own daily moves (the market's part taken out) over the last year."""
    x=t.r[k-n+1:k+1][:,u]; m=x.mean(1); mm=m-m.mean(); b=(x*mm[:,None]).sum(0)/(mm**2).sum(); return x-np.outer(m,b)
def pick(k,top,kind):
    u=t.largest(k); e=parts(k,u); s=e.mean(0)/((e-e.mean(0)).std(0)+1e-9); sd=e.std(0)+1e-9; z=lambda v:(v-v.mean())/(v.std()+1e-9); w5=e[-5:].sum(0)/sd; w10=e[-10:].sum(0)/sd; m1=e[-21:].sum(0)/sd; m3=e[-63:].sum(0)/sd; strong=np.argsort(-s)
    if kind=="strong": v=s
    elif kind=="dip of a week in the 60 strongest": v=np.full(len(u),-99.); j=strong[:60]; v[j]=-w5[j]
    elif kind=="dip of two weeks in the 60 strongest": v=np.full(len(u),-99.); j=strong[:60]; v[j]=-w10[j]
    elif kind=="rise of a week in the 60 strongest": v=np.full(len(u),-99.); j=strong[:60]; v[j]=w5[j]
    elif kind=="fell most this week (all 200)": v=-w5
    elif kind=="rose most this week (all 200)": v=w5
    elif kind=="strong over 1 month": v=m1
    elif kind=="strong over 3 months": v=m3
    elif kind=="strong, and a dip helps a little": v=z(s)-.35*z(w5)
    elif kind=="own line at its 60-day high": c=np.cumsum(e,0); v=np.where(c[-1]>=c[-60:].max(0)-1e-12,s,-9+s*.01)
    return u[np.argsort(-np.nan_to_num(v,nan=-99),kind="stable")][:top]
class K(o.Tables):
    def __init__(s,kind): s.__dict__.update(t.__dict__); s.kind=kind
    def own(s,k,top=20): return pick(k,top,s.kind)
def one(a):
    kind,cyc,top=a; q=K(kind); step=max(cyc//2,1); r=np.array([(o.book(q,s,True,top=top,cycle=cyc,check=5 if cyc>=5 else cyc)+o.book(q,s+step,True,top=top,cycle=cyc,check=5))/2 for s in((0,2) if cyc==5 else (0,cyc//4 or 1))]); return a,r
if __name__=="__main__":
    J=[("strong",21,20)]+[(k,c,20) for k in("strong","dip of a week in the 60 strongest","dip of two weeks in the 60 strongest","rise of a week in the 60 strongest","fell most this week (all 200)","rose most this week (all 200)","strong over 1 month","strong over 3 months","strong, and a dip helps a little","own line at its 60-day high") for c in(5,10,15)]+[("strong, and a dip helps a little",21,20)]
    base=None
    with Pool(3) as p:
        for a,r in p.imap(one,J):
            if base is None: base=r.mean(0)
            s=f"{a[0]:40} {a[1]:2} days"
            for x,y in P: h=(d>=x)&(d<=y); q=o.numbers(r[:,h]); e=(r.mean(0)-base)[h]; s+=f" | {q['a_year_pct']:5.1f} fall {q['worst_fall_pct']:6.1f} sharpe {q['sharpe']:.2f} ({e.mean()*25000:+.1f}, t {e.mean()/e.std()*len(e)**.5 if e.std()>0 else 0:.1f})"
            print(s,flush=True)
