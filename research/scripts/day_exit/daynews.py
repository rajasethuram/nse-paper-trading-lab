# Day trades and company news that arrives while the trade is open (9:15 to 14:55)
import os; S=os.environ["LAB_TESTS"]
import sys; sys.path.insert(0,S+"/oldt")
import warnings; warnings.filterwarnings("ignore")
import sqlite3
from tlib import *; import see,final; from see import O,D,c,T,fo_o,fo_n
def news(db,a,b):
    con=sqlite3.connect(f"file:{S}/labroot/data/{db}?mode=ro&immutable=1",uri=True); return pd.read_sql("select at,symbol,kind,bad from announcements where at>=? and at<? and kind!='routine'",con,params=[a,b])
NEW=news("tradelab.sqlite","2021-12-25","2027"); OLD=news("old_years.sqlite","2015-12-25","2019-12-31")
def rep(nm,x): x=np.asarray(x)*25000; print(f"   {nm:44} {len(x):5} trades  avg Rs {x.mean():5.0f}  won {(x>0).mean()*100:3.0f}%  worst tenth {np.quantile(x,.1):6.0f}",flush=True)
for per,Q,old,nn in(("2016-2019",O,True,OLD),("2022-2026",D,False,NEW)):
    s=final.scores("old" if old else "new",see); m=r.trades(s,Q["out"],Q["rk"],200,k=4,fo=fo_o if old else fo_n); cols=list(O["cols"]) if old else list(pd.read_pickle(S+"/all/swb.pkl")["cols"]); ds=[str(x)[:10] for x in Q["days"]]
    a,b=np.nonzero(m); k=[(ds[i],cols[j],Q["out"]["ret"][i,j]-c) for i,j in zip(a,b) if ds[i]>=("2016" if old else "2022") and np.isfinite(Q["out"]["ret"][i,j])]; P=pd.DataFrame(k,columns=["d","s","r"])
    nn=nn[nn.symbol.isin(P.s.unique())].copy(); nn["d"]=nn["at"].str[:10]; nn["t"]=nn["at"].str[11:16]; day=nn[(nn.t>="09:15")&(nn.t<"14:55")]
    g=day.groupby(["d","symbol"]).agg(t=("t","min"),kinds=("kind",lambda x:",".join(sorted(set(x))))); P=P.join(g,on=["d","s"]); pr=nn[nn.t<"09:15"].groupby(["d","symbol"]).size(); P["pre"]=[ (d,s_) in pr.index for d,s_ in zip(P.d,P.s)]
    print("==",per,len(P),"trades"); rep("no news during the day",P[P.t.isna()].r); rep("news during the day",P[P.t.notna()].r)
    for kd in("results","orders","deal","money","press","rating","legal","query","people","payout"): x=P[P.kinds.fillna("").str.contains(kd)]; len(x)>=15 and rep("  of these: "+kd,x.r)
    print("   big losers (3% stop):",(P.r<-.029).sum(),"of these with news during the day %.0f%%; all trades with news during the day %.0f%%"%(P[P.r<-.029].t.notna().mean()*100,P.t.notna().mean()*100))
    if old: P0=P
