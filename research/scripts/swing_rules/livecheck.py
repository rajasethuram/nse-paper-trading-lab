# The live book replayed day by day against the research simulation, same days, same decisions.
import sys,os,sqlite3,json,numpy as np,pandas as pd,pickle; os.environ["TRADELAB_OFFLINE"]="1"; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from datetime import date; from multiprocessing import Pool; from tradelab import momentum_book as mb,simulator as sim,own_strength as o
S=__import__("os").environ["LAB_TESTS"]+""; base=mb.cfg(); mb.cfg=lambda:{**base,"calm_capital":0,"rule_from":""}; mb.fill_history=lambda *a,**k:0; mb.BUY_AT_CLOSE=""
def go(a):
    db,start,n=a; con,days=sim._fresh(f"{S}/{db}/data/tradelab.sqlite",start,n); prob=[]; info=[]
    for d in days:
        r=mb.run(con,date.fromisoformat(d)); con.commit(); prob+=sim.check(con,d)
        for x in r["decisions"]: info.append((d,"list",x["half"],x.get("share"),len(x["sell"]),len(x["buy"]),len(x.get("sized",[]))))
        for x in r["brake"]: info.append((d,"brake",x["half"],x["share"],x["why"],len(x["sized"])))
        for x in r["stops"]: info.append((d,"stop",x))
        for k in ("renamed","unlisted","no_price"):
            if r[k]: info.append((d,k,r[k]))
    nav=pd.read_sql_query("select date,half,nav,invested from mom_nav order by date",con); orders=con.execute("select status,side,count(*) from mom_orders group by 1,2").fetchall(); return a,days,nav,prob,info,[tuple(x) for x in orders]
if __name__=="__main__":
    J=[("labold","2017-06-01",130),("labold","2018-08-01",130),("labroot","2022-01-03",130),("labroot","2024-06-03",130),("labroot","2020-01-01",130),("labroot","2025-09-01",130),("labroot","2026-03-02",130),("labold","2019-04-01",130)]
    with Pool(4) as q: Z=q.map(go,J,chunksize=1)
    T={}
    for (db,start,n),days,nav,prob,info,orders in Z:
        if db not in T: c=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); T[db]=o.tables(c)
        t=T[db]; k=int(np.searchsorted(t.dates,days[0])); print("=====",days[0],days[-1],"problems",prob[:3],"orders",orders)
        for h in(0,1):
            x=nav[nav.half==h].set_index("date"); v=x.nav; st=k-o.FIRST+10*h; m=o.book(t,st,True); i0=k+10*h; j=min(k+len(days)-1,len(m)-1); live=v.loc[t.dates[j]]/v.loc[t.dates[i0]]-1; test=np.prod(1+m[i0+1:j+1])-1; a=v.pct_change().reindex(t.dates[i0+1:j+1]).to_numpy(); d=a-m[i0+1:j+1]; print(f"  half {h}: live {live*100:+.1f}% test {test*100:+.1f}% | biggest difference on one day {np.nanmax(np.abs(d))*100:.2f}% on {t.dates[i0+1:j+1][int(np.nanargmax(np.abs(d)))]}, correlation {np.corrcoef(a,m[i0+1:j+1])[0,1]:.4f}, invested at the end {x.invested.iloc[-1]/x.nav.iloc[-1]*100:.0f}%")
        for i in [y for y in info if y[1] in ("renamed","unlisted","no_price")][:4]: print("     ",*i)
        
