import json,sqlite3,sys,pandas as pd; sys.path.insert(0,"."); from tradelab.data.corp_actions import factor; S=__import__("os").environ["LAB_TESTS"]+""; A=[]
for i in "1234": A+=json.load(open(f"{S}/labanc/acts_{i}.json"))
g={}
for x in A:
    f=factor(x[2] or "")
    if f and x[1] and x[1]!="-": g.setdefault((x[0],pd.to_datetime(x[1],format="%d-%b-%Y").strftime("%Y-%m-%d")),{})[x[2].strip()]=f
two={k:v for k,v in g.items() if len(v)>1}; print("days with a split or bonus:",len(g),"with two different notices:",len(two)); px=[sqlite3.connect(f"file:{S}/{d}/data/tradelab.sqlite?mode=ro",uri=True) for d in("labold","labroot")]
ok=n=0
for (s,d),v in sorted(two.items(),key=lambda z:z[0][1]):
    r=None
    for c in px: r=r or c.execute("select open/prev_close from daily_bars where symbol=? and date=? and prev_close>0",(s,d)).fetchone()
    p=1
    for f in v.values(): p*=f
    if r:
        n+=1; best="product" if abs(r[0]/p-1)<.25 else "single" if any(abs(r[0]/f-1)<.25 for f in v.values()) else "?"; ok+=best=="product"
        print(d,s,"opened at",round(r[0],3),"product",round(p,3),"parts",[round(f,3) for f in v.values()],best,list(v)[:2] if best!="product" else "")
print("product right in",ok,"of",n)
