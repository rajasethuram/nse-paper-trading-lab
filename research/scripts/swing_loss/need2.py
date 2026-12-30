from base import *
import json
W,N=load("2018-07-02"); t=o.Tables(*W,N); out={}; 
for y in range(2018,2027):
    k=int(np.searchsorted(t.dates,f"{y}-07-01")); a=set(t.largest(k,200)); b=[j for j in t.largest(k,500) if j not in a]; out[t.dates[k]]=[t.names[j] for j in b]
json.dump(out,open(S+"/twin/need2.json","w")); u={x for v in out.values() for x in v}; print({d:len(v) for d,v in out.items()},len(u),"companies",sum(len(v) for v in out.values()),"filings")
