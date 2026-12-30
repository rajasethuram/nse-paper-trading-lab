# The website after the evenings of 30 and 31 December, built from the rehearsal's swing book (made-up prices) and real old days. Only to look at the page.
import os, sys, json; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/dry3"; os.environ["TRADELAB_OFFLINE"]="1"; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from datetime import date
from tradelab.db import session
from tradelab import momentum_book as mb, cloud_day, autopsy, checks, website as w
data=w.load(); last=sys.argv[1]
with session() as con:
    cloud_day.start_clean(con); m=autopsy.Moves(con)
    for d,n in (("2026-12-28","2026-12-29"),("2026-12-29","2026-12-30"),("2026-12-30","2026-12-31"),("2026-12-31","2027-01-01")):
        r=mb.run(con,date.fromisoformat(d)); con.commit()
        if d>="2026-12-30":
            out={"upto":d,"next_day":n,"momentum":{},"day_trades":[{"net":0.0,"trades":[]}],"calls":[{}],"old_swing":[],"momentum_alerts":{}}
            for b in ("main","calm"):
                v=mb.view(con,b,d); out["momentum"][b]={"nav":v["nav"][-1],"realised":v["realised"],"positions":v["positions"],"brake":v["brake"],"orders":[o for o in v["orders"] if o["decided_on"]>=d or o["fill_date"]==d]}
            out["where_money_went"]={k:x for k,x in autopsy.report(con,d).items() if k!="day"}
            for k in ("day trades","older swing"): out["where_money_went"].pop(k,None)
            w.book(con,data,out)
        if d==last: break
    w.chain(data); data["now"]["checks"]=checks.run(con,data,last)
    for c in data["now"]["checks"]: print(c["ok"],"|",c["what"],"|",c["seen"])
print(w.save(data)); print(json.dumps(data["now"]["funds"],indent=0))
