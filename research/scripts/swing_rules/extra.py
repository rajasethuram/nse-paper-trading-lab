import pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""; L=pd.read_pickle(S+"/ins/list.pkl"); B=pd.read_pickle(S+"/ins/todo.pkl"); print(B[["src","xml","bank"]].head(2).to_string())
for d in(L,B): d["q"]=pd.to_datetime(d.q); d["when"]=pd.to_datetime(d.when)
L=L.sort_values("when").drop_duplicates(["symbol","q","cons"]); L["src"]=L.xbrl.where(L.xbrl.notna()&~L.xbrl.astype(str).str.endswith("-"),L.html); L["xml"]=L.src.astype(str).str.lower().str.endswith(".xml"); I=L.set_index(["symbol","q","cons"]); al=set(I.index); have=set(zip(B.symbol,B.q,B.cons)); ya=lambda q:(q-pd.DateOffset(years=1))+pd.offsets.MonthEnd(0); need=set()
for s,q,c in zip(B.symbol,B.q,B.cons):
    p=(s,ya(q),c)
    if p in have: continue
    if p in al: need.add(p)
    elif (s,q,not c) in al and (s,ya(q),not c) in al: need|={(s,q,not c),(s,ya(q),not c)}
need-=have; E=I.loc[sorted(need)].reset_index(); E=E[E.src.notna()&E.src.astype(str).str.startswith("http")]; E["w"]=(E.q>="2021-07-01").astype(int); E=E.sort_values(["w","q"]).drop(columns="w").reset_index(drop=True); print(len(E),"extra files",E.groupby(E.q.dt.year).size().to_dict(),"xml",round(E.xml.mean()*100),"%"); E[["symbol","q","when","cons","src","xml","bank"]].to_pickle(S+"/ins/todo2.pkl")
