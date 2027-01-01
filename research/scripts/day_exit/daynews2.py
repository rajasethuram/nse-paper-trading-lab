import os; src=open(os.environ["LAB_TESTS"]+"/early/early.py").read().split('print("-- leave everything at a fixed hour")')[0]; exec(src); import sqlite3
con=sqlite3.connect(f"file:{S}/labroot/data/old_years.sqlite?mode=ro&immutable=1",uri=True); nn=pd.read_sql("select at,symbol from announcements where at>='2017' and at<'2020' and kind!='routine'",con); nn["d"]=nn["at"].str[:10]; nn["m"]=nn["at"].str[11:13].astype(int)*60+nn["at"].str[14:16].astype(int)-555; nn=nn[(nn.m>=0)&(nn.m<340)]; first=nn.groupby(["d","symbol"]).m.min().to_dict()
dd=[d for d,g in zip(days,good) if g]; F=np.array([[first.get((dd[i],use[order[i,j]]),-1) for j in range(4)] for i in range(nd)]); print("trades with news during the day:",(F>=0).sum(),"of",F.size)
def rule(f): 
    X=base4[:,:,END].copy()
    for i,j in zip(*np.nonzero(F>=0)):
        t=f(i,j,F[i,j]); 
        if t is not None: X[i,j]=base4[i,j,min(t,END)]
    return X.sum(1)
for w in(1,2,5,15): say(f"buy back {w} minutes after any news",rule(lambda i,j,t:t+w))
def worse(x,w): return lambda i,j,t:(t+w+1 if (P[i,j,min(t+w,END)]/P[i,j,min(t,END)]-1)>x else None)
for x in(0,.003,.005,.01): say(f"only if it rose {x*100:.1f}% in 5 minutes after the news",rule(worse(x,5)))
say("only if it fell after the news (the other way)",rule(lambda i,j,t:(t+6 if P[i,j,min(t+5,END)]<P[i,j,min(t,END)] else None)))
