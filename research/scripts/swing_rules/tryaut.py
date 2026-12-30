import sys,json,sqlite3,time; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from tradelab import autopsy,db
con=db.connect(sys.argv[1]); t=time.time()
print([tuple(r) for r in con.execute("SELECT session_date,setup,style,status,COUNT(*) FROM trades GROUP BY 1,2,3,4")], [tuple(r) for r in con.execute("SELECT half,COUNT(*) FROM mom_positions GROUP BY half")])
r=autopsy.report(con,sys.argv[2],look_up=len(sys.argv)>3); print(round(time.time()-t,1),"s")
for k,v in r.items():
    if k=="day": continue
    print("==",k,{a:b for a,b in v.items() if a!="list"})
    for x in v["list"][:9]: print("  ",x["symbol"],x["from"],x["to"],x["how"],x["amount"],x["net"],x["parts"],x["cause"],{q:x[q] for q in("late_1_min","too_big","facts","warnings") if q in x})
