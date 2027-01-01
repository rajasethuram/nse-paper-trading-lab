import sys; S=__import__("os").environ["LAB_TESTS"]; sys.path.insert(0,S+"/oldt")
import warnings; warnings.filterwarnings("ignore")
from tlib import *; import see,final; from see import O,D,c,T,day
print(list(D["out"]),list(O["out"]),list(D.keys()))
W=["Mon","Tue","Wed","Thu","Fri"]; res=[];mk=[]
for per,Q,old in(("old",O,True),("new",D,False)):
    d,y=day(final.scores(per,see),old); dd=pd.to_datetime([str(x)[:10] for x in Q["days"]]); yy=np.array([x.year for x in dd]); u=(yy>=2016) if old else (yy>=2022)
    dd=dd[u]; assert len(dd)==len(d),(len(dd),len(d)); s=pd.DataFrame({"d":d,"y":y},index=dd); res.append(s[s.d!=0])
A=pd.concat(res).sort_index(); A=A[~A.index.duplicated()]; A["w"]=A.index.dayofweek
print("DAY TRADES",len(A),"days",A.index[0].date(),A.index[-1].date(),"mean",round(A.d.mean()))
for i,w in enumerate(W):
    x=A[A.w==i].d; o=A[(A.w!=i)&(A.w<5)].d; t=(x.mean()-o.mean())/np.sqrt(x.var()/len(x)+o.var()/len(o)); print(w,len(x),"avg",round(x.mean()),"won",round((x>0).mean()*100),"% | vs others",round(x.mean()-o.mean()),"t %.1f"%t,{int(y):int(round(g.mean())) for y,g in A[A.w==i].groupby(A.index[A.w==i].year).d})
# market: all stocks of the panel, most traded 200
p=pd.read_pickle(S+"/all/pan.pkl"); print({k:(v.shape,str(v.index[0])[:10],str(v.index[-1])[:10]) for k,v in p.items() if hasattr(v,"shape") and getattr(v,"ndim",0)==2})
