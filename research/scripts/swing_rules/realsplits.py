import os,sys; os.environ["TRADELAB_ROOT"]=os.path.expanduser("~/tradelab-cloud"); sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from datetime import date,timedelta
from tradelab.data import corp_actions as ca
from tradelab.db import session
with session() as con:
    q=lambda:{(r[0],r[1]):r[2] for r in con.execute("select symbol,ex_date,factor from corp_actions")}
    a=q(); d=date(2026,12,29); n=ca.fetch(con,d-timedelta(days=430),d+timedelta(days=30)); con.commit(); b=q()
    print("read",n,"rows",len(a),"->",len(b)); print([(k,a.get(k),round(v,4)) for k,v in b.items() if abs((a.get(k) or 9)-v)>1e-4])
