import os; src=open(os.environ["LAB_TESTS"]+"/early/early.py").read().split('print("-- leave everything at a fixed hour")')[0]; exec(src)
R=np.arange(nd)
def more(n,d):
    m=pd.Series(d).groupby(R//21).sum(); q=d-base; cu=np.cumsum(d); print(f"{n:34} Rs {d.mean():4.0f} ({q.mean():+4.0f}, t {T(q) if q.std()>0 else 0:4.1f}) won {(d>0).mean()*100:3.0f}% avg loss day {d[d<=0].mean():6.0f} worst day {d.min():6.0f} worst month {m.min():7.0f} fall {(cu-np.maximum.accumulate(cu)).min():7.0f} {[int(round(q[yr==y].mean())) for y in np.unique(yr)]}",flush=True)
more("wait until 15:00",base)
for x in(300,500,750,1000,1500,2000,2500):
    c_=B<=-x; t=np.where(c_.any(1),c_.argmax(1),END); more(f"out when the day stands at -{x}",B[R,np.minimum(t+1,END)]); g=t<END; print("    acts on %.0f%% of days; of these waiting ended better in %.0f%%, in a profit in %.0f%%"%(g.mean()*100,(base[g]>B[R,np.minimum(t+1,END)][g]).mean()*100,(base[g]>0).mean()*100))
