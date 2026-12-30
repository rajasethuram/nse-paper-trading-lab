# Do insider trades tell anything about the next weeks? Known in the evening of day d, bought at the close of d+1. Universe: the most traded stocks at that time.
import pickle,numpy as np,pandas as pd,sys; S=__import__("os").environ["LAB_TESTS"]+""; D=pd.read_pickle(S+"/ins/pit.pkl"); D["day"]=pd.to_datetime(D.date.str[:11],format="%d-%b-%Y",errors="coerce"); D=D[D.day.notna()]; num=lambda x:pd.to_numeric(x,errors="coerce").fillna(0)
D["val"]=num(D.secVal); D["n"]=num(D.secAcq); own=D.personCategory.isin(["Promoters","Promoter Group"]); boss=D.personCategory.isin(["Director","Key Managerial Personnel","Immediate relative"]); eq=D.secType.str.lower().str.contains("equity|shares",na=False)
K={"promoter buys":own&(D.acqMode=="Market Purchase")&eq,"director buys":boss&(D.acqMode=="Market Purchase")&eq,"promoter sells":own&(D.acqMode=="Market Sale")&eq,"director sells":boss&(D.acqMode=="Market Sale")&eq,"pledge made":D.acqMode.eq("Pledge Creation"),"pledge freed":D.acqMode.eq("Revokation of Pledge"),"pledge seized":D.acqMode.eq("Invocation of pledge"),"staff sells":D.personCategory.eq("Employees/Designated Employees")&(D.acqMode=="Market Sale")}
def nw(x,h):
    x=x[np.isfinite(x)]; n=len(x)
    if n<60: return 0
    e=x-x.mean(); v=(e@e)/n+2*sum((1-k/(h+1))*(e[k:]@e[:-k])/n for k in range(1,h+1)); return x.mean()/(v/n)**.5 if v>0 else 0
def tables(db):
    ret,turn,opn,cls=pickle.load(open(f"{S}/swhy/wide_{db}.pkl","rb")); r=ret.fillna(0); days=pd.to_datetime(ret.index); g=np.log1p(r.clip(-.9,3)).cumsum().to_numpy(); money=turn.rolling(126,min_periods=100).mean().to_numpy(); c=cls.to_numpy(); ok=np.isfinite(c)&(c>=20)&np.isfinite(money); rk=pd.DataFrame(np.where(ok,money,np.nan)).rank(axis=1,ascending=False).to_numpy(); return ret,days,g,money,rk
def event(days,cols,mask,by="val"):
    x=D[mask]; ci={s:i for i,s in enumerate(cols)}; x=x[x.symbol.isin(ci)]; i=np.searchsorted(days.values,x.day.values); m=i<len(days); out=np.zeros((len(days),len(cols))); np.add.at(out,(i[m],x.symbol.map(ci).to_numpy()[m]),(x[by].to_numpy() if by else np.ones(len(x)))[m]); return out
if __name__=="__main__":
    for db in("labold","labroot"):
        ret,days,g,money,rk=tables(db); T=len(days); print("=====",db,str(days[0])[:10],str(days[-1])[:10]); yr=days.year.to_numpy()
        for top in(200,500):
            U=rk<=top
            for nm,mask in K.items():
                if nm=="staff sells" and top==500: continue
                v=event(days,list(ret.columns),mask); roll=pd.DataFrame(v).rolling(21,min_periods=1).sum().to_numpy(); 
                for need in((1e6,1e7) if "pledge" not in nm else (1,)):
                    if "pledge" in nm: roll=pd.DataFrame(event(days,list(ret.columns),mask,None)).rolling(21,min_periods=1).sum().to_numpy()
                    F=U&(roll>=need); s=f"  top {top} {nm:15} last month {'>= Rs %.0f lakh'%(need/1e5) if need>1 else 'any':14} {F[130:].sum(1).mean():5.1f} stocks a day"
                    for h in(5,21,63):
                        f=np.full(g.shape,np.nan); f[:T-1-h]=np.exp(g[1+h:]-g[1:T-h])-1; f=np.where(U,np.clip(f,-.6,1.5),np.nan); a=np.nanmean(np.where(F,f,np.nan),1); b=np.nanmean(np.where(U&~F,f,np.nan),1); d=(a-b)*100; o=np.isfinite(d); yy=np.unique(yr[o]); s+=f" | {h:2} days {np.nanmean(d):+.2f}% t {nw(d,h):+.1f} years up {sum(np.nanmean(d[yr==y])>0 for y in yy)}/{len(yy)}"
                    print(s,flush=True)
