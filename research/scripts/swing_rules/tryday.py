import sys,json; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import autopsy as a,db
con=db.connect(sys.argv[1]); r=a.report(con,"2026-12-29"); print({k:(v if not isinstance(v,dict) else {i:j for i,j in v.items() if i!="list"}) for k,v in r.items()})
