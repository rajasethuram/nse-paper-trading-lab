# The evening of 30 December and the trades of 31 December on a throwaway copy. Prices of both days are MADE UP: the bars of 29 December again,
# every stock +0.4% / -0.2%, so that the money can be checked by hand.
import os, sys, json; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/dry3"; os.environ["TRADELAB_OFFLINE"]="1"; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from datetime import date
from tradelab.db import session
from tradelab import momentum_book as mb, cloud_day, checks, autopsy
MOVE={"2026-12-30":1.004,"2026-12-31":0.998,"2027-01-01":1.003}
with session() as con:
    con.execute("DELETE FROM daily_bars WHERE date>'2026-12-29'"); con.execute("DELETE FROM index_bars WHERE date>'2026-12-29'")
    prev="2026-12-29"; cols=[r[1] for r in con.execute("PRAGMA table_info(daily_bars)")]; ic=[r[1] for r in con.execute("PRAGMA table_info(index_bars)")]
    for d,m in MOVE.items():
        q=",".join({"date":f"'{d}'","open":f"close*{(1+m)/2}","high":f"close*{max(1,m)*1.004}","low":f"close*{min(1,m)*.996}","close":f"close*{m}","prev_close":"close"}.get(c,c) for c in cols)
        con.execute(f"INSERT INTO daily_bars SELECT {q} FROM daily_bars WHERE date='{prev}'")
        q=",".join({"date":f"'{d}'","open":"close","high":f"close*{max(1,m)}","low":f"close*{min(1,m)}","close":f"close*{m}","prev_close":"close"}.get(c,c) for c in ic)
        con.execute(f"INSERT INTO index_bars SELECT {q} FROM index_bars WHERE date='{prev}'"); prev=d
    con.commit()
    cloud_day.start_clean(con)
    for d in ("2026-12-28","2026-12-29",*MOVE):
        r=mb.run(con,date.fromisoformat(d)); con.commit()
        print("\n=====",d,"fills",r["fills"],"funds",r.get("funds"),"stops",r["stops"],"brake",r["brake"],"warning",r.get("warning"))
        for x in r["decisions"]: print("  decision half",x["half"],"share",x.get("share"),"sell",x["sell"],"buy",x["buy"],"sized",len(x.get("sized",[])),"keep",len(x["keep"]))
        for h,c in mb._cash(con).items():
            inv,nav=mb._nav(con,h,d,c); f={s:round((con.execute("SELECT qty FROM mom_positions WHERE half=? AND symbol=?",(h,s)).fetchone() or [0])[0]*(mb._last_close(con,s,d) or 0)) for s in mb.funds()}
            n=len(mb._stocks(con,h)); st=sum(p["qty"]*mb._last_close(con,p["symbol"],d) for p in mb._stocks(con,h))
            print(f"  half {h:2d}: nav {nav:12,.0f} cash {c:12,.0f} stocks {n:2d} = {st:11,.0f} ({st/nav*100:4.1f}%) gold {f[mb.cfg()['gold']]:9,.0f} ({f[mb.cfg()['gold']]/nav*100:4.1f}%) overnight {f[mb.cfg()['idle']]:9,.0f} ({f[mb.cfg()['idle']]/nav*100:4.1f}%)")
        for o in con.execute("SELECT half,symbol,side,qty,target_value,note FROM mom_orders WHERE status='pending' AND half<10 ORDER BY half, side DESC, id"): print("    order",dict(o)) if d in ("2026-12-30","2026-12-31") else None
