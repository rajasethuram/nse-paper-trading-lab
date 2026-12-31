# Protect the day's profit, closer look: neighbours and the days it changes
import os; src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"early.py")).read().split('print("-- leave everything at a fixed hour")')[0]; exec(src)
def first(cond): return np.where(cond.any(1),cond.argmax(1),END)
def lock(B,X,keep): pk=np.maximum.accumulate(B,1); t=first((pk>=X)&(B<=pk*keep)); return B[np.arange(len(B)),np.minimum(t+1,END)],t
for X in(1000,1250,1500,1750,2000,2500):
    for k in(0,.25,.4,.5,.6): d,t=lock(B,X,k); say(f"after +{X}, leave at {k*100:.0f}% of the best",d)
d,t=lock(B,1500,.5); i=t<END; pk=np.maximum.accumulate(B,1)[:,END]; up=pk>=1500
print("days it acts:",i.sum(),"of",nd,"| there it gave",round(d[i].mean()),"waiting gave",round(base[i].mean()),"| better on",round((d[i]>base[i]).mean()*100),"%")
print("days that stood at +1500:",up.sum(),"ended in a loss: waiting",(base[up]<0).sum(),"with the rule",(d[up]<0).sum(),"| month results won",[round((pd.Series(x).groupby(np.arange(nd)//21).sum()>0).mean()*100) for x in(base,d)],"worst 21 days",[round(pd.Series(x).groupby(np.arange(nd)//21).sum().min()) for x in(base,d)])
