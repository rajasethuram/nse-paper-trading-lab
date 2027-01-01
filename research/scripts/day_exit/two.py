import os,sys; S=os.environ["LAB_TESTS"]; sys.path.insert(0,S+"/oldt")
import warnings; warnings.filterwarnings("ignore")
from tlib import *; import see,final; from see import O,D,c,T,day
for per,Q,old in(("2016-2019",O,True),("2022-2026",D,False)):
    d,y=day(final.scores("old" if old else "new",see),old); yy=np.array([int(str(x)[:4]) for x in Q["days"]]); u=(yy>=2016) if old else (yy>=2022)
    ok=(Q["rk"]<=200)&np.isfinite(Q["out"]["ret"]); mk=-np.nanmean(np.where(ok,Q["out"]["ret"],np.nan),1)[u]*100; g=np.where(ok,Q["out"]["gap"],np.nan); gap=np.nanmean(np.where(np.abs(g)<.18,g,np.nan),1)[u]*100
    prev=pd.Series(mk+gap).shift().to_numpy(); k=(d!=0)&np.isfinite(mk)&np.isfinite(gap); d,mk,gap,prev,yr=d[k],mk[k],gap[k],prev[k],y[k]; L=d<0
    print("==",per,len(d),"days avg",round(d.mean()),"loss days %.0f%%"%(L.mean()*100),"| two in a row: %.1f times a year"%((L[1:]&L[:-1]).sum()/len(d)*250),"| longest run",max(len(s) for s in "".join("x" if a else " " for a in L).split()),"| after two loss days: avg",round(d[2:][L[1:-1]&L[:-2]].mean()),"won %.0f%%"%((d[2:][L[1:-1]&L[:-2]]>0).mean()*100))
    print("  link with the market (average stock, open to 15:00): corr %.2f"%np.corrcoef(d,mk)[0,1])
    for a,b in((-9,-1),(-1,-.3),(-.3,.3),(.3,1),(1,9)): m=(mk>=a)&(mk<b); print(f"   average stock {a}..{b}%: {m.sum()} days ({m.mean()*100:.0f}%) avg {d[m].mean():.0f} won {(d[m]>0).mean()*100:.0f}%")
    for nm,v in(("gap at the open",gap),("market the day before",prev)):
        q=np.nanquantile(v,[0,.2,.4,.6,.8,1]); print("  ",nm,[(f"{q[i]:.1f}..{q[i+1]:.1f}",round(d[(v>=q[i])&(v<=q[i+1])].mean()),f"{(d[(v>=q[i])&(v<=q[i+1])]>0).mean()*100:.0f}%") for i in range(5)])
        hi=v>=q[4]; print("     skip the top fifth:",round(np.where(hi,0,d).mean()),"skip the bottom fifth:",round(np.where(v<=q[1],0,d).mean()))
