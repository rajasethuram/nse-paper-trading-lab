import sys; sys.argv=["x","none"]; import run10; from run10 import *
r=[]
for j,k in E:
    u=t.largest(k-1); s=np.nan_to_num(o.score(R0[k-o.YEAR:k][:,u])[0],nan=-9); L=list(u); rk=int((s>s[L.index(j)]).sum())+1 if j in L else 999; r.append((R0[k,j]-R0[k,u].mean(),D[k],t.names[j],rk))
s=sorted(x for x in r if x[3]<=35); a=sorted(r); print("strong, first day against the market, worst:",[(f"{x[0]*100:.1f}%",x[1],x[2]) for x in s[:5]],"best",[(f"{x[0]*100:.1f}%",x[2]) for x in s[-3:]],len(s)); print("all, worst:",[(f"{x[0]*100:.1f}%",x[1],x[2]) for x in a[:4]],len(a))
# how often does the live list of 20 fall 3.5% or more behind Nifty on one day?
import run3; t.calm=False; t.rule=None; k0=int(np.searchsorted(D,"2007-01-01")); hits=0; n=0; ex=[]; N=t.nifty if hasattr(t,"nifty") else None; mv=[]
for st in range(0,21,3):
    for k in range(k0+st,len(D)-23,21):
        j=t.own(k); x=R0[k+2:k+23][:,j].mean(1); m=R0[k+2:k+23][:,t.largest(k)].mean(1); mv.append((x-m,x)); 
A=np.concatenate([a for a,_ in mv]); B=np.concatenate([b for _,b in mv]); print(f"days: the 20 fall 3.5%+: {np.mean(B<=-.035)*100:.2f}% of days; 2.5%+ behind the average of the 200: {np.mean(A<=-.025)*100:.2f}%  (1 in {1/max(np.mean(A<=-.025),1e-9):.0f}); worst {A.min()*100:.1f}%")
