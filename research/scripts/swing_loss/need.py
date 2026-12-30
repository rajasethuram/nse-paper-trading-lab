# which filings the test needs: the 35 best of every day since July 2018
from base import *
W,N=load("2018-07-02"); t=o.Tables(*W,N); need={}; k0=int(np.searchsorted(t.dates,"2018-07-02"))
for k in range(k0,len(t.dates)):
    u=t.largest(k); s=np.nan_to_num(o.score(t.r[k-o.YEAR+1:k+1][:,u])[0],nan=-9)
    for j in u[np.argsort(-s,kind="stable")][:35]: need.setdefault(t.names[j],[]).append(t.dates[k])
import json; json.dump({s:[v[0],v[-1],sorted({(d[:4]+"Q"+str((int(d[5:7])-1)//3)) for d in v})] for s,v in need.items()},open(S+"/twin/need.json","w")); print(len(need),"companies",sum(len({d[:7] for d in v}) for v in need.values()),"company months")
