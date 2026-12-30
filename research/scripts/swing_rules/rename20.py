# Join the prices of companies that changed their symbol (NSE's own list of changes), then the same 20-year test.
import csv,pickle,sys,numpy as np,pandas as pd; from datetime import datetime; S=__import__("os").environ["LAB_TESTS"]+""
W=pickle.load(open(S+"/swhy/wide_fixed.pkl","rb")); ret,turn,opn,cls=W; dates=np.array(ret.index).astype(str); pos={d:i for i,d in enumerate(dates)}
rows=[]
for r in csv.reader(open(S+"/symchg/symbolchange.csv",encoding="latin-1")):
    if len(r)<4: continue
    try: d=datetime.strptime(r[-1].strip(),"%d-%b-%Y").strftime("%Y-%m-%d")
    except ValueError: continue
    a,b=r[-3].strip(),r[-2].strip()
    if a!=b and d>="2006-01-02": rows.append((d,a,b))
rows.sort(); print(len(rows),"changes since 2006")
c=cls.to_numpy().copy(); r_=ret.to_numpy().copy(); t_=turn.to_numpy().copy(); o_=opn.to_numpy().copy(); names={n:i for i,n in enumerate(cls.columns)}; done=skipped=0; why={}; joined=[]
for d,a,b in rows:                                              # oldest first, so that chains A -> B -> C work
    if a not in names or b not in names: why["one of the two never seen"]=why.get("one of the two never seen",0)+1; continue
    i,j=names[a],names[b]; k=int(np.searchsorted(dates,d)); A=np.flatnonzero(np.isfinite(c[:,i])); B=np.flatnonzero(np.isfinite(c[:,j]))
    A=A[A<=k+10]; B=B[B>=k-10]                                    # a symbol can be used again later by another company
    if not len(A) or not len(B): why["no prices on both sides"]=why.get("no prices on both sides",0)+1; continue
    e,s=A[-1],B[0]
    if s<=e or s-e>15: why["not next to each other"]=why.get("not next to each other",0)+1; continue
    lo=0; g=np.flatnonzero(np.isfinite(c[:s,j])); lo=g[-1]+1 if len(g) else 0      # the new symbol had an earlier life: leave it alone
    for m in(c,r_,t_,o_): m[lo:s,j]=m[lo:s,i]; m[:s,i][lo:s]=np.nan
    joined.append((a,b,dates[e],dates[s],round(float(c[s,j]/c[e,j]-1),3),round(float(r_[s,j]),3))); done+=1
print("joined",done,why); odd=[x for x in joined if abs(x[4]-x[5])>.02]; print("first day differs from the plain change:",len(odd),odd[:25])
f=lambda m:pd.DataFrame(m,index=ret.index,columns=ret.columns); pickle.dump((f(r_),f(t_),f(o_),f(c)),open(S+"/swhy/wide_names.pkl","wb")); print(joined[-8:])
