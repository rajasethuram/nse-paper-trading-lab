import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; import fund
for db in("labold","labroot"):
    L=load(db); f=fund.facts(fund.table()); P=fund.panel(f,L["dates"],L["cols"],L["G"],L["close"]); T=len(L["dates"]); o={}
    for k in range(260,T,21): u=universe(L,k); o.setdefault(str(L["dates"][k])[:7],[]).append((np.isfinite(P["margin_ch"][k,u]).mean(),np.isfinite(P["sales_g"][k,u]).mean(),np.isfinite(P["margin"][k,u]).mean()))
    print(db,{a:tuple(int(round(100*x)) for x in np.mean(b,0)) for a,b in o.items()})
