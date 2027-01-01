import sys; S=__import__("os").environ["LAB_TESTS"]; sys.path.insert(0,S+"/oldt")
import warnings; warnings.filterwarnings("ignore")
from tlib import *; import see,final; from see import O,D,c,T,day
import sqlite3
con=sqlite3.connect("file:/root/tradelab-cloud/data/tradelab.sqlite?mode=ro",uri=True)
print(con.execute("select name,min(date),max(date),count(*) from index_bars where name like '%ifty 50' or name like 'NIFTY 50%' group by name").fetchall())
nf=pd.read_sql("select date,open,close from index_bars where name='NIFTY 50' collate nocase",con).drop_duplicates("date").set_index("date"); nr=(nf.close/nf.open-1)
def more(n,d,b,y):
    q=d-b; m=pd.Series(d).groupby(np.arange(len(d))//21).sum(); cu=np.cumsum(d); print(f"  {n:38} Rs {d.mean():4.0f} ({q.mean():+4.0f}, t {T(q) if q.std()>0 else 0:4.1f}) won {(d>0).mean()*100:3.0f}% sharpe {d.mean()/d.std()*250**.5:.2f} avg loss day {d[d<=0].mean():6.0f} worst day {d.min():6.0f} worst month {m.min():7.0f} fall {(cu-np.maximum.accumulate(cu)).min():7.0f} {[int(round(q[y==j].mean())) for j in np.unique(y)]}")
for per,Q,old in(("old",O,True),("new",D,False)):
    sc=final.scores(per,see); d,y=day(sc,old); dd=np.array([str(x)[:10] for x in Q["days"]]); yy=np.array([int(x[:4]) for x in dd]); u=(yy>=2016) if old else (yy>=2022); dd=dd[u]
    s=np.where(np.isfinite(sc)&(Q["rk"]<=200),sc,-np.inf); top=np.sort(s,1)[:,-4:].mean(1); top=pd.Series(np.where(np.isfinite(top),top,np.nan)); rel=(top/top.rolling(250,min_periods=60).median().shift())[u].to_numpy()
    nm=pd.Series(nr).reindex(dd).to_numpy(); ok=np.isfinite(nm)&(d!=0); print(per,"days",ok.sum(),"of",len(d)); k=ok; 
    if k.sum()>100:
        b,n,yy2=d[k],nm[k],y[k]; more("as it is",b,b,yy2); print("   when Nifty rose >0.5%% from the open: %d days, avg %.0f, won %.0f%% | fell >0.5%%: %d days, avg %.0f, won %.0f%%"%((n>.005).sum(),b[n>.005].mean(),(b[n>.005]>0).mean()*100,(n<-.005).sum(),b[n<-.005].mean(),(b[n<-.005]>0).mean()*100))
        for h in(.25,.5,1): more(f"buy Nifty fund for {h*100:.0f}% beside",b+h*1e5*(n-.0008),b,yy2)
    k=(d!=0)&np.isfinite(rel); b,r,yy2=d[k],rel[k],y[k]; more("as it is",b,b,yy2)
    for a,z_ in((0,.9),(.9,1.1),(1.1,9)): g=(r>=a)&(r<z_); print(f"   strength {a}-{z_}: {g.sum()} days avg {b[g].mean():.0f} won {(b[g]>0).mean()*100:.0f}% worst {b[g].min():.0f}")
    more("half the money when strength < 0.9",np.where(r<.9,b/2,b),b,yy2); more("no trade when strength < 0.9",np.where(r<.9,0,b),b,yy2); more("no trade when strength < 0.75",np.where(r<.75,0,b),b,yy2)
