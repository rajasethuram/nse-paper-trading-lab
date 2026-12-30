import os,sys; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/dry"; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from datetime import date
from tradelab import momentum_book as mb
from tradelab.data import corp_actions as ca
from tradelab.db import session
with session() as con:
    old={(r[0],r[1]):r[2] for r in con.execute("select symbol,ex_date,factor from corp_actions")}
    print("rows before",len(old),"first",min(k[1] for k in old),"last",max(k[1] for k in old))
    mb._year_of_splits(con,date(2026,12,29)); con.commit()
    new={(r[0],r[1]):r[2] for r in con.execute("select symbol,ex_date,factor from corp_actions")}
    print("rows after",len(new)); ch=[(k,old.get(k),round(v,4)) for k,v in new.items() if abs((old.get(k) or 9)-v)>1e-4]; print(len(ch),"changed or new"); print(ch[:60])
