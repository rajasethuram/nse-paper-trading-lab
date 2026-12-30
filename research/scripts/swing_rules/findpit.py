import sys,re; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.data.nse_http import NseHttp
h=NseHttp(); O=__import__("os").environ["LAB_TESTS"]+"/nsejs/"
for page in("companies-listing/corporate-filings-insider-trading","companies-listing/corporate-integrated-filing"):
    r=h.get("https://www.nseindia.com/"+page,headers={"Referer":"https://www.nseindia.com/"}); t=r.text; open(O+page.split("/")[-1]+".html","w").write(t); js=re.findall(r'<script[^>]+src="([^"]+)"',t); print(page,r.status_code,len(t),len(js)); print([j for j in js][:60]); print(sorted(set(re.findall(r'/api/[A-Za-z0-9_\-/]+',t)))[:40]); print(sorted(set(x for x in re.findall(r'[A-Za-z0-9_\-/\.]*(?:pit|insider)[A-Za-z0-9_\-/\.]*',t,re.I)))[:60])
