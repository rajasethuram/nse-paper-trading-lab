import sqlite3,numpy as np,pandas as pd
S=__import__("os").environ["LAB_TESTS"]; W=["Mon","Tue","Wed","Thu","Fri"]
def show(n,x):
    x=x.dropna(); x=x[x.index.dayofweek<5]; print("==",n,len(x),x.index[0].date(),x.index[-1].date())
    for i,w in enumerate(W):
        a=x[x.index.dayofweek==i]; o=x[x.index.dayofweek!=i]; print(w,len(a),"avg %.3f%%"%(a.mean()*100),"fell %.0f%%"%((a<0).mean()*100),"| vs others t %.1f"%((a.mean()-o.mean())/np.sqrt(a.var()/len(a)+o.var()/len(o))),{int(y):round(g.mean()*100,2) for y,g in a.groupby(a.index.year)} if i==4 else "")
p=pd.read_pickle(S+"/all/pan.pkl"); ok=(p["rank"]<=200); ix=pd.to_datetime([str(d)[:10] for d in p["open"].index])
d=(p["close"]/p["open"]-1).where(ok); d=d.where(d.abs()<.25).mean(axis=1); d.index=ix; show("200 most traded stocks, open to close",d)
n=(p["close"]/p["close"].shift()-1).where(ok); n=n.where(n.abs()<.25).mean(axis=1); n.index=ix; show("200 most traded stocks, whole day",n)
con=sqlite3.connect("file:/root/tradelab-cloud/data/tradelab.sqlite?mode=ro",uri=True)
for (t,) in con.execute("select name from sqlite_master where type='table'").fetchall():
    cols=[c[1] for c in con.execute(f"pragma table_info({t})")]
    if "index" in t or "close" in cols: print(t,cols[:9],con.execute(f"select count(*) from {t}").fetchone())
