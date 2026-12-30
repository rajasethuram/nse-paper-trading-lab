import sys,re,json; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.data.nse_http import NseHttp
h=NseHttp(); O=__import__("os").environ["LAB_TESTS"]+"/nsejs/"
for u in("/dist/js/components/corporate-filing/csps/insider-trading-csp.js?v=24122026","/dist/js/sections/corporate-filings.js?v=24122026"):
    r=h.get("https://www.nseindia.com"+u,headers={"Referer":"https://www.nseindia.com/companies-listing/corporate-filings-insider-trading"}); t=r.text; open(O+u.split("/")[-1].split("?")[0],"w").write(t); print(u,r.status_code,len(t))
    for m in re.finditer(r"corporates-pit[a-zA-Z\-]*",t): print("   ",t[max(0,m.start()-160):m.end()+200].replace("\n"," "))
