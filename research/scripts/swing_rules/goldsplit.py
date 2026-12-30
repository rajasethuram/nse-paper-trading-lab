# the real program through gold's 1:100 split of 19 December 2019 (it is not in NSE's list of splits)
import sys,os,json; os.environ["TRADELAB_OFFLINE"]="1"; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
from datetime import date
from tradelab import simulator as sim, momentum_book as mb
con,days=sim._fresh(f"{S}/labold/data/tradelab.sqlite","2019-10-15",50); real=mb.cfg
mb.cfg,mb.BUY_AT_CLOSE=lambda: real()|{"rule_from":"","funds_from":"","calm_capital":0,"idle":"LIQUIDBEES"},""
bad=[]
for d in days:
    r=mb.run(con,date.fromisoformat(d)); con.commit(); bad+=sim.check(con,d)
    if "2019-12-16"<=d<="2019-12-24" or r["unlisted"]:
        g=con.execute("SELECT SUM(qty) FROM mom_positions WHERE symbol='GOLDBEES'").fetchone()[0] or 0; nav=sum(mb._nav(con,h,d,c)[1] for h,c in mb._cash(con).items())
        print(d,"units",g,"price",mb._last_close(con,"GOLDBEES",d),"gold worth",round(g*(mb._last_close(con,"GOLDBEES",d) or 0)),"book",round(nav),"unlisted",r["unlisted"],"funds",r["funds"])
print("money errors",bad[:3],len(bad),days[0],days[-1])
