# do the parts of the loss report add up to the book's money, with the two funds in it? Every evening of the rehearsal is replayed from the start.
import os, sys, json; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/dry3"; os.environ["TRADELAB_OFFLINE"]="1"; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from datetime import date
from tradelab.db import session
from tradelab import momentum_book as mb, cloud_day, autopsy, checks
with session() as con:
    cloud_day.start_clean(con); m=autopsy.Moves(con); was={"main":2e6,"calm":2e6}
    for d in ("2026-12-28","2026-12-29","2026-12-30","2026-12-31","2027-01-01"):
        mb.run(con,date.fromisoformat(d)); con.commit()
        for b in ("main","calm"):
            nav=sum(mb._nav(con,h,d,c)[1] for h,c in mb._cash(con).items() if (h<10)==(b=="main"))
            t=sum(x["net"] for x in autopsy.swing_trades(con,d,b,m,today=True)); a=sum(x["net"] for x in autopsy.swing_trades(con,d,b,m))
            f=[(x["symbol"],round(x["net"]),{k:round(v) for k,v in x["parts"].items() if round(v)}) for x in autopsy.swing_trades(con,d,b,m,today=True) if x["symbol"] in mb.funds()]
            print(d,b,f"day: money {nav-was[b]:10,.2f} parts {t:10,.2f} | since start: money {nav-2e6:10,.2f} parts {a:10,.2f}",f); was[b]=nav
    v=mb.view(con,"main"); print([ (p["symbol"],p["qty"],p["fund"],p["value"]) for p in v["positions"] if p["fund"]])
    print([o for o in v["orders"] if o["symbol"] in mb.funds()][:4])
