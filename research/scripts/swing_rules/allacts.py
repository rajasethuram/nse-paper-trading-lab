import sys,json; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from datetime import date,timedelta; from tradelab.data.nse_http import shared; from tradelab.data import corp_actions as ca
a,b=(date.fromisoformat(x) for x in sys.argv[1:3]); out=[]; d=a
while d<=b:
    n=(d+timedelta(days=32)).replace(day=1); r=shared().get(ca.URL.format(frm=f"{d:%d-%m-%Y}",to=f"{n-timedelta(days=1):%d-%m-%Y}"),api=True,headers={"Referer":"https://www.nseindia.com/companies-listing/corporate-filings-actions"}); j=r.json() if r.status_code==200 else []; out+=[(x["symbol"],x.get("exDate"),x.get("subject",""),x.get("faceVal"),x.get("isin")) for x in j]; d=n
json.dump(out,open(sys.argv[3],"w")); print(a,b,len(out))
