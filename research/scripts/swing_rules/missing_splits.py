# Which splits/bonuses/demergers of 2015-2026 are missing in my list, and what did NSE write about them?
import sqlite3,sys; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from datetime import date,timedelta; from tradelab.data.nse_http import shared; from tradelab.data import corp_actions as ca
S=__import__("os").environ["LAB_TESTS"]+""; ev=[]
for db in("labold","labroot"):
    c=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); ev+=c.execute("select b.date,b.symbol,b.open/b.prev_close,b.close/b.prev_close from daily_bars b left join corp_actions a on a.symbol=b.symbol and a.ex_date=b.date where b.series='EQ' and b.prev_close>0 and b.close/b.prev_close<0.7 and b.open/b.prev_close<0.7 and b.turnover>5e6 and a.symbol is null and (b.isin is null or b.isin not like 'INF%') order by b.date").fetchall()
print(len(ev),"falls of 30% or more that were already there at the open and have no split in the list")
for d,s,o,cl in ev:
    x=date.fromisoformat(d); r=shared().get(ca.URL.format(frm=f"{x-timedelta(days=6):%d-%m-%Y}",to=f"{x+timedelta(days=6):%d-%m-%Y}")+f"&symbol={s.replace('&','%26')}",api=True,headers={"Referer":"https://www.nseindia.com/companies-listing/corporate-filings-actions"}); j=r.json() if r.status_code==200 else []
    print(d,s,round(o,3),round(cl,3),[(y.get("exDate"),y.get("subject")) for y in j][:4])
