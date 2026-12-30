# Which swing book covers the day trades' losing days best? Two halves (as live), sold at the open, bought at the close, all charges. Half the money each, day by day.
import sys,sqlite3; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from multiprocessing import Pool
db=sys.argv[1]; per={"labold":"old","labroot":"new"}[db]; L=load(db); T,n=L["r"].shape; dd=[str(x)[:10] for x in L["dates"]]; WILD=pd.DataFrame(L["r"]).rolling(126,min_periods=100).std().to_numpy()
con=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); nif=pd.Series(dict(con.execute("select date,close from index_bars where name='Nifty 50'"))).astype(float).sort_index().reindex(dd).ffill(); weak=(nif<nif.rolling(200,min_periods=150).mean()).to_numpy(); nr=nif.pct_change().fillna(0)
day=pd.read_pickle(f"{S}/swhy/dayres_{per}.pkl")
def pk(kind,k):
    u=universe(L,k); m=mom(L,k,u)
    if kind[0]=="c": w=WILD[k,u]; g=w<=np.nanquantile(w,2/3); u,m=u[g],m[g]
    top=10 if "w" in kind and weak[k] else 20
    return u[np.argsort(-m,kind="stable")][:top]
def run(a): kind,st=a; return book(L,lambda k:pk(kind,k),st,21,None,20)
V={"momentum (main, live)":"m","calm: without the wildest third":"c","calm book as live (half in a weak market)":"cw","main, half in a weak market":"mw"}
def line(nm,x):
    c=x.cumsum(); mo=x.groupby(x.index.str[:7]).sum(); f=lambda n:(x.groupby(np.arange(len(x))//n).sum()>0).mean()*100; k=(x>0).astype(int).rolling(20).sum().dropna(); q=x.groupby(x.index.str[:4]+"q"+((x.index.str[5:7].astype(int)-1)//3+1).astype(str)).sum()
    return f"{nm:46} {x.mean()*1e5:+5.0f} Rs a day, days won {(x>0).mean()*100:.0f}% ({(x>0).mean()*20:.1f} of 20), 13+ in {(k>=13).mean()*100:.0f}% of stretches, weeks {f(5):.0f}%, months {(mo>0).mean()*100:.0f}%, quarters {(q>0).mean()*100:.0f}%, worst month {mo.min()*100:.1f}%, fall {(c-c.cummax()).min()*100:.1f}%, sharpe {x.mean()/x.std()*250**.5:.2f}"
if __name__=="__main__":
    with Pool(4) as q: R=dict(zip(V,[np.array(q.map(run,[(k,s) for s in (0,5,10,15)])) for k in V.values()]))
    print("=====",db); base=None
    for nm,X in R.items():
        sw=[pd.Series((X[i]+X[i+2])/2,index=dd)[285:-1] for i in(0,1)]; B=day.index.intersection(sw[0].index); d=day[B]
        a=[line("",s[B]) for s in sw]; print(line(nm+" alone",sw[0][B])); 
        for w in(.5,): 
            for i in(0,1): print(line(f"   {w*100:.0f}% day trades + this, start {i+1}",w*d+(1-w)*sw[i][B]))
    x=nr[B]; print(line("Nifty fund alone",x)); print(line("   50% day trades + Nifty fund",.5*d+.5*x)); print(line("day trades alone",d))
