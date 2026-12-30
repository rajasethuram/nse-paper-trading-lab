import sys,json,re; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.data.nse_http import NseHttp
h=NseHttp(); R={"Referer":"https://www.nseindia.com/companies-listing/corporate-filings-insider-trading"}
r=h.get("https://www.nseindia.com/api/corporates-pit-gg?index=equities&from_date=22-12-2026&to_date=29-12-2026",api=True,headers=R).json(); x=r.get("data") if isinstance(r,dict) else r
import collections; print(collections.Counter(y["regulation"] for y in x)); tags=collections.Counter(); modes=collections.Counter(); cats=collections.Counter()
for y in x[:14]:
    t=h.get(y["xmlFileName"].replace("nsearchives.nseindia.in","nsearchives.nseindia.com"),headers=R).text
    f=re.findall(r'<(?:[A-Za-z\-]+:)?([A-Za-z0-9]+)\b[^>]*contextRef="([^"]*)"[^>]*>([^<]{1,120})<',t)
    if y is x[0]: print(len(t)); print([(a,b,c) for a,b,c in f][:70])
    for a,b,c in f:
        tags[a]+=1
        if "Mode" in a: modes[c]+=1
        if "Categor" in a: cats[c]+=1
print(modes); print(cats); print(tags.most_common(60))
