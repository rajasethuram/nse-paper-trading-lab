import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from pit import D,K,event; import pickle,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""
print("by year of filing",D.day.dt.year.value_counts().sort_index().to_dict()); print({k:D[m].day.dt.year.value_counts().sort_index().to_dict() for k,m in K.items() if k in("director buys","promoter buys","pledge made","director sells")})
R=pickle.load(open(f"{S}/swhy/feat_labroot.pkl","rb")); y=np.array([str(d)[:4] for d in R["dates"]]); a=[R["names"].index(x) for x in("boss_buys","owner_sells","pledged","seized")]
for u in np.unique(y): print(u,[round(float((R["X"][y==u][:,:,i]!=0).mean()),2) for i in a])
print(D[(D.day>"2026-06-01")].acqMode.value_counts().head(8).to_dict(), D[(D.day>"2026-06-01")].symbol.nunique(), D[D.day>"2026-06-01"].head(3).T.to_string()[:1200])
