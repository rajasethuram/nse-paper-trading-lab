# Does news of ANOTHER company of the same industry move our stock? Daily, both periods.
import os; S=os.environ["LAB_TESTS"]
import sys; sys.path.insert(0,S+"/oldt")
import warnings; warnings.filterwarnings("ignore")
import sqlite3,json
from tlib import *; import see,final; from see import O,D,c,T,fo_o,fo_n
IND=json.load(open("/home/user/nse-paper-trading-lab/tradelab/industry.json")); print("industries",len(set(IND.values())),pd.Series(IND).value_counts().head(25).to_dict())
def q(db,sql,p): return pd.read_sql(sql,sqlite3.connect(f"file:{S}/labroot/data/{db}?mode=ro&immutable=1",uri=True),params=p)
def tt(a): a=np.asarray(a,float); a=a[np.isfinite(a)]; return a.mean()/a.std()*len(a)**.5 if len(a)>2 else 0
for per,Q,old,db,a,b in((("2022-2026",D,False,"tradelab.sqlite","2021-12-20","2027"),) if "new" in sys.argv else (("2016-2019",O,True,"old_years.sqlite","2015-12-20","2020"),)):
    cols=list(O["cols"]) if old else list(pd.read_pickle(S+"/all/swb.pkl")["cols"]); ds=[str(x)[:10] for x in Q["days"]]; n,m=len(ds),len(cols); cx={s:i for i,s in enumerate(cols)}; dx={d:i for i,d in enumerate(ds)}
    if old:
        bars=q(db,"select symbol,date,open,close,prev_close from daily_bars where date>=? and date<?",[a,b]); bars=bars[bars.symbol.isin(cx)&bars.date.isin(dx)]; bars=bars.drop_duplicates(["symbol","date"]); mv=np.full((n,m),np.nan); mv[bars.date.map(dx),bars.symbol.map(cx)]=bars.close/bars.prev_close-1
    else:
        p=pd.read_pickle(S+"/all/pan.pkl"); cl=p["close"]; cl.index=[str(x)[:10] for x in cl.index]; mv=(cl/cl.shift()-1).reindex(index=ds,columns=cols).to_numpy()
    mv=np.array(mv); mv[np.abs(mv)>.25]=np.nan; rk=np.asarray(Q["rk"]); liq=rk<=500; big=rk<=200; ret=-np.asarray(Q["out"]["ret"])            # + = the stock rises from the open to 15:00 (stop ignored)
    N=q(db,"select at,symbol,kind,bad from announcements where at>=? and at<? and kind in ('results','orders','deal','legal','press','money','rating')",[a,b]); N=N[N.symbol.isin(cx)]; D0=np.array(ds); t=N["at"].str[11:16]; d=N["at"].str[:10]
    N["i"]=np.searchsorted(D0,d.to_numpy()); N["same"]=d.isin(dx)&(t<"15:30"); N["j"]=N.symbol.map(cx)
    # the day the market could react first: same day when filed before 15:30, else the next session
    N["act"]=np.where(d.isin(dx)&(t>="15:30"),N.i+1,N.i); N=N[N.act<n]; has=np.zeros((n,m),bool); has[N.act,N.j]=True
    pre=N[(t.loc[N.index]<"09:05")|(t.loc[N.index]>="15:30")|~d.loc[N.index].isin(dx)]; night=np.zeros((n,m),bool); night[pre.act,pre.j]=True
    ind=np.array([IND.get(s,"") for s in cols]); grp={g:np.flatnonzero(ind==g) for g in set(ind) if g}; u=np.array([x>=("2016" if old else "2022") for x in ds])
    mk=np.nanmean(np.where(big,mv,np.nan),1); ab=mv-mk[:,None]; rm=np.nanmean(np.where(big,ret,np.nan),1); ar=ret-rm[:,None]
    print("\n=====",per)
    for lab,lo,hi in(("a company ROSE 5%+ with news",.05,.3),("a company FELL 5%+ with news",-.3,-.05),("a company rose 5%+ WITHOUT news",.05,.3)):
        same,nxt,cnt=[],[],0; each={}
        for i in np.flatnonzero(u)[1:-1]:
            e=np.flatnonzero(liq[i]&(ab[i]>=lo)&(ab[i]<=hi)&(has[i] if "WITHOUT" not in lab else ~has[i]))
            for j in e:
                g=grp.get(ind[j]); 
                if g is None: continue
                o_=g[(g!=j)&big[i,g]]; 
                if len(o_)<3: continue
                x=np.nanmean(ab[i,o_]); y_=np.nanmean(ar[i+1,o_]); same.append(x); nxt.append(y_); cnt+=1; each.setdefault(ind[j],[]).append(x)
        print(f" {lab}: {cnt} cases | others of its industry SAME day {np.mean(same)*100:+.2f}% against the market (t {tt(same):.1f}), up in {np.mean(np.array(same)>0)*100:.0f}% | NEXT day open to 15:00 {np.nanmean(nxt)*100:+.3f}% (t {tt(nxt):.1f})")
        if "WITHOUT" not in lab: e=sorted(((np.mean(v)*100,k,len(v)) for k,v in each.items() if len(v)>=40)); print("    weakest/strongest pull:",[(k,round(v,2),c_) for v,k,c_ in e[:3]+e[-4:]])
    # our picks
    s=final.scores("old" if old else "new",see); mm=r.trades(s,Q["out"],Q["rk"],200,k=4,fo=fo_o if old else fo_n); pi,pj=np.nonzero(mm); ok=u[pi]&np.isfinite(Q["out"]["ret"][pi,pj]); pi,pj=pi[ok],pj[ok]; R=(Q["out"]["ret"][pi,pj]-c)*25000; rows=[]
    for i,j in zip(pi,pj):
        g=grp.get(ind[j],np.array([],int)); g=g[(g!=j)&liq[i,g]]; bg=g[big[i,g]]; y1=ab[i-1,g] if len(g) else np.array([]); nw=has[i-1,g] if len(g) else np.array([],bool)
        rows.append((night[i,g].any() if len(g) else False,night[i,bg].any() if len(bg) else False,bool(((y1>=.04)&nw).any()),bool(((y1<=-.04)&nw).any()),np.nanmean(ab[i-1,bg]) if len(bg)>2 else np.nan,np.nanmean(mv[i,bg]-0) if len(bg)>2 else np.nan,(g.size)))
    K=pd.DataFrame(rows,columns=["night","nightbig","up","down","peer1","peer0","n"]); K["R"]=R; 
    def rep(nm,x): print(f"   {nm:58} {len(x):5} trades avg Rs {x.R.mean():5.0f} won {(x.R>0).mean()*100:3.0f}%")
    print(" OUR DAY TRADES"); rep("all",K); rep("another company of the industry filed news overnight",K[K.night]); rep("  a large one did",K[K.nightbig]); rep("  none did",K[~K.night]); rep("one rose 4%+ with news the day before",K[K.up]); rep("one fell 4%+ with news the day before",K[K.down]); rep("neither",K[~K.up&~K.down])
    z=K.dropna(subset=["peer1"]); w=pd.qcut(z.peer1,5,labels=False); print("   industry's move the day before, weakest to strongest fifth:",[int(round(z.R[w==k].mean())) for k in range(5)])
    z=K.dropna(subset=["peer0"]); w=pd.cut(z.peer0,[-1,-.01,0,.01,1],labels=False); print("   industry's move ON the day (not known before): fell 1%+, fell, rose, rose 1%+:",[(int(round(z.R[w==k].mean())),f"{(z.R[w==k]>0).mean()*100:.0f}%",int((w==k).sum())) for k in range(4)])
