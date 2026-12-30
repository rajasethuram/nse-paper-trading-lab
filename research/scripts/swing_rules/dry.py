import os,sys,json; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/dry"; os.environ["TRADELAB_OFFLINE"]="1"; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from datetime import date; from tradelab import momentum_book as mb,cloud_day as cd,autopsy; from tradelab.db import session
c0=mb.cfg(); mb.cfg=lambda:{**c0,"rule_from":sys.argv[1]}
with session() as con:
    cd.start_clean(con)
    for d in (date(2026,12,28),date(2026,12,29)): r=mb.run(con,d); print(d,{k:(v if not isinstance(v,list) or len(str(v))<700 else len(v)) for k,v in r.items() if v})
    con.commit(); v=mb.view(con); print({k:v[k] for k in("next_in_sessions","brake","rule","last_decision")}); print("nav",v["nav"])
    for o in v["orders"]:
        if o["status"]=="pending": print(o["half"],o["side"],o["symbol"],o["qty"],o["target_value"],o["note"])
    print("calm nav",mb.view(con,"calm")["nav"][-1])
