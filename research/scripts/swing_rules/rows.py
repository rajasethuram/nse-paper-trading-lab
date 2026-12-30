import sys,json; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import autopsy as a,db
con=db.connect(sys.argv[1]); m=a.Moves(con)
o=a.older_trades(con,"2026-12-29",m,a.plan_money())
for r in o: print(json.dumps({k:(round(v) if isinstance(v,float) else v) for k,v in r.items() if k not in("facts",)},default=str)[:700])
print("TOTAL",json.dumps(a.total(o),default=str))
for b in("main","calm"):
    try: x=a.swing_trades(con,"2026-12-29",b,m,None)
    except TypeError as e: print(e); break
    print(b,json.dumps(a.total(x),default=str)); print([ (r["symbol"],round(r["net"]),r["cause"],{k:round(v) for k,v in r["parts"].items()}) for r in sorted(x,key=lambda r:r["net"])[:7]])
