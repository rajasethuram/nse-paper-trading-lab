import pickle,numpy as np,pandas as pd,sys; S=__import__("os").environ["LAB_TESTS"]+""; R,d=pickle.load(open(S+"/swhy/"+(sys.argv[1] if len(sys.argv)>1 else "long20.pkl"),"rb"))
def alpha(y,x): X=np.c_[np.ones(len(x)),x]; b=np.linalg.lstsq(X,y,rcond=None)[0]; e=y-X@b; se=np.sqrt(e.var()*np.linalg.inv(X.T@X)[0,0]); return b[0]*25000,b[0]/se
def st(X,g):
    x=X[:,g]; y=(np.prod(1+x,1)**(250/x.shape[1])-1)*100; nav=np.cumprod(1+x,1); dd=((nav/np.maximum.accumulate(nav,1)-1).min(1))*100; m=x.mean(0); c=np.cumsum(np.log1p(x),1); f=lambda h:(c[:,h:]-c[:,:-h]>0).mean()*100
    return f"{np.median(y):5.1f}% a year (worst start {y.min():5.1f}) fall {np.median(dd):4.0f}% (worst {dd.min():.0f}) sharpe {m.mean()/m.std()*250**.5:.2f} | up: months {f(21):.0f}% quarters {f(63):.0f}% years {f(250):.0f}%"
P={"NEVER SEEN 2007 to June 2016":("2007-02-15","2016-06-30"),"seen, July 2016 to Dec 2026":("2016-07-01","2026-12-31"),"all 20 years":("2007-02-15","2026-12-31")}
for nm,(a,b) in P.items():
    g=(d>=a)&(d<=b); print("==",nm,int(g.sum()),"days"); P1=list(R)[0]; b0=R[P1][:,g].mean(0)
    for k,X in R.items():
        s=f"  {k:24} {st(X,g)}"
        if k!=P1: m=X[:,g].mean(0); al,t=alpha(m,b0); s+=f" | beyond plain {al:+.1f} pts t {t:+.1f}; difference {(m-b0).mean()*25000:+.1f} t {(m-b0).mean()/(m-b0).std()*len(m)**.5:+.1f}"
        print(s)
yr=np.array([x[:4] for x in d]); print('== year by year (%):',' | '.join(list(R)[:3]))
print("  "+"  ".join(f"{y}: "+" | ".join(f"{(np.median(np.prod(1+R[k][:,yr==y],1))-1)*100:+.0f}" for k in list(R)[:3]) for y in np.unique(yr)[1:]))
if len(sys.argv)<3:
 for nm,a,b in(("crash 2008 (8 Jan to 27 Oct)","2008-01-08","2008-10-27"),("rebound 2009 (9 Mar to 10 Jun)","2009-03-09","2009-06-10"),("fall 2011","2010-11-05","2011-12-20"),("Covid crash 2020","2020-02-14","2020-03-23"),("rebound 2020","2020-03-24","2020-08-31"),("fall 2024/25","2024-09-26","2025-03-04")):
     g=(d>=a)&(d<=b); print(f"  {nm:34}"," ".join(f"{k} {(np.median(np.prod(1+X[:,g],1))-1)*100:+.0f}%" for k,X in R.items()))
