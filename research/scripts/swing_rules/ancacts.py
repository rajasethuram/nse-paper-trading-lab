import os,sys; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/labanc"; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from datetime import date; from tradelab.db import session; from tradelab.data import corp_actions as ca
with session() as con:
    for y in range(2005,2016):
        for a,b in((date(y,1,1),date(y,6,30)),(date(y,7,1),date(y,12,31))):
            try: n=ca.fetch(con,a,b); con.commit(); print(a,b,n,flush=True)
            except Exception as e: print(a,b,repr(e)[:120],flush=True)
    print(con.execute("select count(*),min(ex_date),max(ex_date) from corp_actions").fetchone()); print([tuple(r) for r in con.execute("select substr(ex_date,1,4),count(*),sum(factor is not null and factor<1) from corp_actions group by 1").fetchall()])
