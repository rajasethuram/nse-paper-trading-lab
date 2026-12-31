# The day trades minute by minute, 2017-2019: leave at a profit for the day, leave and take the next picks, protect a profit, or leave at an earlier hour.
import sys; S=__import__("os").environ["LAB_TESTS"]; sys.path.insert(0,S+"/oldt")
from tlib import *; import see,final; from see import O,c,T
import warnings; warnings.filterwarnings("ignore")
A=np.load(S+"/mins/stocks.npy",mmap_mode="r"); m=pd.read_pickle(S+"/mins/stocks.pkl"); md=[str(d)[:10] for d in m["days"]]; nm=list(m["names"])
sc=pd.DataFrame(final.scores("old",see),index=[str(d)[:10] for d in O["days"]],columns=list(O["cols"])); out=O["out"]
okk=pd.DataFrame(np.isfinite(out["open"])&(np.abs(out["gap"])<.18)&(O["rk"]<=200),index=sc.index,columns=sc.columns); sc=sc.where(okk)
use=[n for n in nm if n in sc.columns]; days=[d for d in md if d in sc.index and d>="2017"]; di=[md.index(d) for d in days]; ni=[nm.index(n) for n in use]
Hi,Cl,Op=(np.asarray(A[k])[di][:,:,ni] for k in(1,3,0)); s=sc.loc[days,use].to_numpy(float); full=np.isfinite(Cl).sum(1)>330; s=np.where(full&np.isfinite(Op[:,0]),s,np.nan); good=np.isfinite(s).sum(1)>=60
s,Hi,Cl,Op=(x[good] for x in(s,Hi,Cl,Op)); yr=np.array([int(d[:4]) for d,g in zip(days,good) if g]); nd=len(yr); print(nd,"days",np.unique(yr,return_counts=True),"cost of a trade %.3f%%"%(c*100))
order=np.argsort(-np.where(np.isfinite(s),s,-np.inf),1)[:,:8]; I=np.arange(nd)[:,None]
def ff(x): return pd.DataFrame(x.reshape(x.shape[0],-1).T).ffill().to_numpy().T
def take(X,k): return np.stack([X[np.arange(nd),:,k[:,j]] for j in range(k.shape[1])],1)
P=take(Cl,order); H=take(Hi,order); op=np.stack([Op[np.arange(nd),0,order[:,j]] for j in range(8)],1)
P=np.stack([ff(P[:,j]) for j in range(8)],1); H=np.where(np.isfinite(H),H,P); END=345
def path(p,h,e,pct=.03,trail=None,be=None,tgt=None,first=0,end=END):
    # p,h: (n,375); e: (n,) entry; first: (n,) first minute. Returns profit after costs at each minute (running or final), and the minute out
    n=len(e); st=e*(1+pct); low=e.copy(); r=np.zeros((n,end+1)); outp=np.full(n,np.nan); f=np.broadcast_to(first,n)
    for t in range(end+1):
        on=np.isnan(outp)&(t>=f)&np.isfinite(p[:,t]); hit=on&(h[:,t]>=st); outp[hit]=(st*1.001)[hit]
        on&=~hit; low=np.where(on,np.fmin(low,p[:,t]),low)
        if trail: st=np.where(on,np.minimum(st,low*(1+trail)),st)
        if be: st=np.where(on&(low<=e*(1-be)),np.minimum(st,e*(1-c)),st)
        if tgt: g=on&(p[:,t]<=e*(1-tgt)); outp[g]=p[:,t][g]
        now=np.where(np.isnan(outp),p[:,t],outp); r[:,t]=np.where(t>=f,1-now/e-c,0)
    return np.nan_to_num(r)
M=25000
def four(**k): return np.stack([path(P[:,j],H[:,j],op[:,j],**k) for j in range(4)],1)*M
base4=four(); B=base4.sum(1); base=B[:,END]
def say(n,d):
    z=d-base; cu=np.cumsum(d); print(f"{n:46} Rs {d.mean():5.0f} a day, won {(d>0).mean()*100:3.0f}%, worst {d.min():6.0f}, fall {(cu-np.maximum.accumulate(cu)).min():7.0f} | {z.mean():+5.0f} t {T(z) if z.std()>0 else 0:5.1f} | by year {[int(round(z[yr==y].mean())) for y in np.unique(yr)]}",flush=True)
say("now: 3% stop, back at 15:00",base)
print("-- leave everything at a fixed hour")
for t,l in((15,"9:30"),(45,"10:00"),(105,"11:00"),(165,"12:00"),(225,"13:00"),(285,"14:00"),(315,"14:30")): say("back at "+l,B[:,t])
def first(cond): return np.where(cond.any(1),cond.argmax(1),END)
print("-- leave everything when the day stands at a profit of X (sold back one minute later)")
def after(t): return np.minimum(t+1,END)
for X in(200,500,750,1000,1500,2000,3000): t=first(B[:,:END+1]>=X); d=B[np.arange(nd),after(t)]; say(f"day at +{X} ({(t<END).mean()*100:.0f}% of days)",d)
print("-- the same, then short the next four picks with the same money until 15:00")
for X in(500,1000,1500,2000):
    t=first(B>=X); a=after(t); d=B[np.arange(nd),a]; e=np.stack([P[np.arange(nd),j,a] for j in range(4,8)],1); g=sum(path(P[:,j],H[:,j],e[:,j-4],first=np.minimum(a+1,END))[:,END] for j in range(4,8))*M; say(f"day at +{X}, then the next four",d+np.where(a<END-15,g,0))
print("-- protect: once the day stood at X, leave when half of the best is gone")
pk=np.maximum.accumulate(B,1)
for X in(500,1000,1500,2000):
    for keep in(.5,.7): t=first((pk>=X)&(B<=pk*keep)); say(f"after +{X}: leave at {keep*100:.0f}% of the best",B[np.arange(nd),after(t)])
print("-- a stop for each trade that follows the price down")
for x in(.01,.015,.02,.025): say(f"stop {x*100:.1f}% above the lowest price",four(trail=x).sum(1)[:,END])
for x in(.01,.015,.02,.03): say(f"after +{x*100:.1f}%: stop at our own price",four(be=x).sum(1)[:,END])
print("-- each trade: take a fixed profit")
for x in(.01,.02,.03,.04,.05): say(f"take {x*100:.0f}%",four(tgt=x).sum(1)[:,END])
up=pk[:,END]>=1500; print("days that stood at +1500 or more at some time:",round(up.mean()*100),"%; their end on average Rs",round(base[up].mean()),"; ended below 0:",round((base[up]<0).mean()*100),"%")
for y in(1500,): t=first(B>=y); i=t<END; print("from the moment of +1500 to 15:00 the day changed on average by Rs",round((base[i]-B[np.arange(nd),after(t)][i]).mean()),"better on",round((base[i]>B[np.arange(nd),after(t)][i]).mean()*100),"% of these days")
