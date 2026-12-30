# the faster brake must give exactly the same numbers as the published one
import os,sys,time,subprocess,sqlite3,importlib.util; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); os.environ["TRADELAB_ROOT"]=S+"/labroot"; os.environ["TRADELAB_OFFLINE"]="1"
from tradelab import simulator as s, momentum_book as mb, momentum as m
con,days=s._fresh(S+"/labroot/data/tradelab.sqlite","2025-01-10",122); full=m._panel; n=0; t0=t1=0
for d in days[::12]:
    top=[p["symbol"] for p in mb.picks(con,d,own=True)]; t=time.time(); a=mb.brake(con,d,top); t0+=time.time()-t
    m._panel=lambda con,start=None,symbols=None:(lambda f:f[f["symbol"].isin(symbols)] if symbols else f)(full(con,start)); t=time.time(); b=mb.brake(con,d,top); t1+=time.time()-t; m._panel=full
    assert a==b,(d,a,b); n+=1
print("same in",n,"cases; seconds each: new",round(t0/n,3),"old",round(t1/n,3)); con.execute("select 1")
print(mb.brake(con,days[0],[]))
