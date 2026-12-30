# when do the swing stocks earn and lose: at night (close to open) or in the day (open to close)? The live list, held 21 sessions, all lists
import sys; import run3; from run3 import *
import numpy as np
t.calm=False; t.rule=None; T=len(D); k0=int(np.searchsorted(D,"2007-01-01")); nights=[]; days=[]; yr=[]; al=[]
has=[x for x in ("night","day","opn","r","growth","cls") if hasattr(t,x)]; print("tables:",has,getattr(t,"night",np.zeros(1)).shape)
held={}
for s in range(0,21,3):
    for k in range(k0+s,T-22,21):
        j=t.own(k)
        for q in range(k+2,min(k+23,T)): held.setdefault(q,[]).append(j)
N,G2=t.night,getattr(t,"day",None)
if G2 is None: G2=(1+t.r)/(1+t.night)-1
for q,L in sorted(held.items()):
    j=np.concatenate(L); nights.append(np.nanmean(N[q][j])); days.append(np.nanmean(G2[q][j])); yr.append(D[q][:4]); u=t.largest(q-1); al.append((np.nanmean(N[q][u]),np.nanmean(G2[q][u])))
n,d,y,al=np.array(nights)*100,np.array(days)*100,np.array(yr),np.array(al)*100
print("all: night %+.3f%% a day (t %.1f), day %+.3f%% (t %.1f); the 200 most traded: night %+.3f, day %+.3f"%(n.mean(),n.mean()/n.std()*len(n)**.5,d.mean(),d.mean()/d.std()*len(d)**.5,al[:,0].mean(),al[:,1].mean()))
for a,b in (("2007","2015"),("2016","2020"),("2021","2026")):
    w=(y>=a)&(y<=b); print(a,b,"night %+.3f day %+.3f (t %.1f) all 200: night %+.3f day %+.3f"%(n[w].mean(),d[w].mean(),d[w].mean()/d[w].std()*w.sum()**.5,al[w,0].mean(),al[w,1].mean()))
print({q:round(d[y==q].mean(),3) for q in sorted(set(y))})
# the day after a weak open: does the fall go on in the day?
for lo,hi in ((-9,-1.5),(-1.5,-.75),(-.75,0),(0,.75),(.75,9)):
    w=(n>=lo)&(n<hi); print("list opens between %.2f and %.2f%%: %d days, then in the day %+.3f%% (t %.1f)"%(lo,hi,w.sum(),d[w].mean(),d[w].mean()/d[w].std()*w.sum()**.5))
