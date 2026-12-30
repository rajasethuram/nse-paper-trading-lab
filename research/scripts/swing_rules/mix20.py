import pickle,numpy as np,pandas as pd,sys; S=__import__("os").environ["LAB_TESTS"]+""; R,d=pickle.load(open(S+"/swhy/final20_crash.pkl","rb"))
def line(nm,x):
    c=x.cumsum(); mo=x.groupby(x.index.str[:7]).sum(); f=lambda n:(x.groupby(np.arange(len(x))//n).sum()>0).mean()*100; q=x.groupby(x.index.str[:4]+"q"+((x.index.str[5:7].astype(int)-1)//3+1).astype(str)).sum(); r20=x.rolling(20).sum().dropna()
    return f"{nm:44} {x.mean()*1e5:+5.0f} Rs a day per lakh, days won {(x>0).mean()*20:.1f} of 20, weeks {f(5):.0f}%, months {(mo>0).mean()*100:.0f}%, quarters {(q>0).mean()*100:.0f}%, worst month {mo.min()*100:.1f}%, worst 20 days {r20.min()*100:.1f}%, fall {(c-c.cummax()).min()*100:.1f}%, sharpe {x.mean()/x.std()*250**.5:.2f}"
for per in("old","new"):
    day=pd.read_pickle(f"{S}/swhy/dayres_{per}.pkl"); print("=====",per,day.index[0],day.index[-1]); lose=None
    for nm,X in R.items():
        for w in(.5,):
            z=[]
            for i in range(len(X)): s=pd.Series(X[i],index=d); B=day.index.intersection(s.index); z.append(w*day[B]+(1-w)*s[B])
            print(line(nm[:44],z[0])); 
        s=pd.Series(X.mean(0),index=d)[B]; dm=day[B]; bad=dm<0; mo=dm.groupby(dm.index.str[:7]).sum(); sm=s.groupby(s.index.str[:7]).sum(); lb=mo[mo<=mo.quantile(.25)].index; print(f"        alone {s.mean()*1e5:+.0f} a day; on the day trades' losing days it made {s[bad].mean()*1e5:+.0f} a day (up on {(s[bad]>0).mean()*100:.0f}%); in the day trades' worst quarter of months {sm[lb].mean()*100:+.1f}% a month; correlation {np.corrcoef(s,dm)[0,1]:+.2f}")
    print(line("day trades alone",dm))
