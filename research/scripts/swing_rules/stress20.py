# The hardest version: real crashes counted, a stock that stops trading loses half, double costs. Same live form (two halves, stop, brakes).
import sys; MODE=sys.argv[1]; sys.argv=["brake.py","own0"]; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); import swinglab
if "cost" in MODE: swinglab.C=swinglab.C*2
import pickle,sqlite3,glob,io,os,zipfile,json,numpy as np,pandas as pd
if __name__=="__main__" and "prep" in MODE:
    ret,turn,opn,cls=pickle.load(open(swinglab.S+"/swhy/wide_long.pkl","rb")); S=swinglab.S; ev=[]
    import subprocess
    for l in open(S+"/swhy/bigfalls.txt"):
        a=l.split()
        if len(a)>6 and a[0].isdigit() and len(a[0])==8 and float(a[3])>.8 and "Scheme" not in l: ev.append((f"{a[0][:4]}-{a[0][4:6]}-{a[0][6:]}",a[1],float(a[5])-1))
    for db in("labold","labroot"):
        c=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); ev+=[tuple(r) for r in c.execute("select b.date,b.symbol,b.close/b.prev_close-1 from daily_bars b left join corp_actions a on a.symbol=b.symbol and a.ex_date=b.date where b.series='EQ' and b.prev_close>0 and b.close/b.prev_close<0.6 and b.open/b.prev_close>0.8 and b.turnover>2e7 and a.symbol is null") if not(r[1]=="ADANIENT" and r[0]=="2015-06-03")]
    n=0
    for d,s,x in ev:
        if s in ret.columns and d in ret.index: ret.loc[d,s]=x; n+=1
    print("real crashes put back:",n,"of",len(ev),[(d,s,round(x,2)) for d,s,x in ev][-8:]); pickle.dump((ret,turn,opn,cls),open(S+"/swhy/wide_crash.pkl","wb"))
    # stopped stocks: half the money gone on the next day
    c=cls.to_numpy(); fin=np.isfinite(c); last=c.shape[0]-1-np.argmax(fin[::-1],0); R=ret.to_numpy().copy(); k=0; O=opn.to_numpy().copy(); C2=c.copy()
    for j,l in enumerate(last):
        if l<c.shape[0]-30: R[l+1,j]=-.5; k+=1
    print("stopped stocks:",k); mk=lambda x:pd.DataFrame(x,index=ret.index,columns=ret.columns); pickle.dump((mk(R),turn,opn,cls),open(S+"/swhy/wide_dead.pkl","wb")); sys.exit()
