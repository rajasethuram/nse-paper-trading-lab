import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; import json
ret,turn,opn,cls=pickle.load(open(S+"/swhy/wide_long.pkl","rb")); A=json.load(open(S+"/labanc/actions.json")); by={}
for s,ex,sub,_ in A:
    try: by.setdefault((s,pd.to_datetime(ex,format="%d-%b-%Y").strftime("%Y-%m-%d")),[]).append(sub)
    except Exception: pass
r=ret.to_numpy(); m=turn.rolling(126,min_periods=60).mean(); rk=m.rank(axis=1,ascending=False).to_numpy(); mk=np.array([np.nanmean(np.where(rk[k]<=200,r[k],np.nan)) if (rk[k]<=200).any() else 0 for k in range(len(r))]); n=int(np.searchsorted(ret.index.to_numpy().astype(str),"2015-06-01"))
for k in range(60,n):
    for j in np.flatnonzero((r[k]<-.185)&(rk[k]<=320)):
        s=ret.columns[j]; d=str(ret.index[k])[:10]; o=opn.iloc[k,j]/ (cls.iloc[k,j]/(1+r[k,j])); print(d,s,f"{r[k,j]*100:.0f}% open/prev {o:.3f} market {mk[k]*100:+.1f}% rank {rk[k,j]:.0f}",by.get((s,d),""))
print("days",n)
