# Write down the decisions of 28 December exactly as they were made, so that every later replay uses them.
import sqlite3,json,re,sys; p=sys.argv[1]; c=sqlite3.connect(p); c.row_factory=sqlite3.Row
have=json.loads((c.execute("select v from kv where k='mom_decided'").fetchone() or ["{}"])[0]); out={}
for h in(0,10):
    top=[]
    for o in c.execute("select symbol,note,target_value from mom_orders where decided_on='2026-12-28' and half=? and side='BUY'",(h,)):
        m=re.match(r"rank (\d+): ([+-]\d+)% in the year to last month",o["note"]); top.append({"rank":int(m[1]),"symbol":o["symbol"],"mom_12_1_pct":float(m[2]),"close":c.execute("select close from daily_bars where symbol=? and date='2026-12-28'",(o["symbol"],)).fetchone()[0]})
    top.sort(key=lambda x:x["rank"]); assert [x["rank"] for x in top]==list(range(1,21)); out[f"2026-12-28:{h}"]={"top":top}
if have: print("already there",list(have)); sys.exit()
if len(sys.argv)>2: c.execute("insert or replace into kv(k,v) values('mom_decided',?)",(json.dumps(out),)); c.commit(); print("written")
print({k:[x["symbol"] for x in v["top"]] for k,v in out.items()})
