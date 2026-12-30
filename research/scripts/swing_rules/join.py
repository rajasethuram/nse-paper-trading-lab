# One continuous price history June 2015 to December 2026 (the Covid crash included). Stocks are matched by their share code (ISIN), or by name.
import pickle,sqlite3,pandas as pd,numpy as np; S=__import__("os").environ["LAB_TESTS"]+""
A=pickle.load(open(S+"/swhy/wide_labold.pkl","rb")); B=pickle.load(open(S+"/swhy/wide_labroot.pkl","rb")); print([x.shape for x in A],[x.shape for x in B],A[0].index[-1],B[0].index[0])
def isin(db,first):
    c=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); q=c.execute("select symbol,isin,min(date),max(date) from daily_bars where isin is not null and isin<>'' group by symbol,isin").fetchall(); return pd.DataFrame(q,columns=["s","isin","a","b"])
o,w=isin("labold",0),isin("labroot",1); print(len(o),len(w)); lo=o.sort_values("b").drop_duplicates("s",keep="last").set_index("s")["isin"]; fw=w.sort_values("a").drop_duplicates("isin",keep="first").set_index("isin")["s"]
new=set(B[0].columns); m={}
for s in A[0].columns:
    if s in new: m[s]=s
    else:
        t=fw.get(lo.get(s)); m[s]=t if t in new else s
d=pd.Series(m); print("same name",sum(k==v and v in new for k,v in m.items()),"renamed",sum(k!=v for k,v in m.items()),"ended before 2020",sum(v not in new for v in m.values())); dup=d[d.duplicated(keep=False)]; print("double",len(dup)); 
for k,v in list(m.items()):
    if v in dup.values and k!=v: m[k]=k
out=[]
for a,b in zip(A,B): a=a.rename(columns=m); x=pd.concat([a,b]); out.append(x)
print([x.shape for x in out]); pickle.dump(tuple(out),open(S+"/swhy/wide_all.pkl","wb")); r=out[0]; k=r.index.get_loc(B[0].index[0]); print("first day of 2020: known returns",r.iloc[k].notna().sum(),"biggest",r.iloc[k].abs().nlargest(5).to_dict(),"before",r.iloc[k-1].notna().sum())
