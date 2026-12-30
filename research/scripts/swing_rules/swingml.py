# A swing brain: learns from all facts of the years before how the next 21 sessions will rank the 200 stocks. Trained once a year, tested on the year after. Fixed choices, no tuning on the test years.
import sys,pickle,time; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from pit import nw
from sklearn.ensemble import HistGradientBoostingRegressor as Trees
H=21
def rows(R,h=H):
    X,u,G=R["X"],R["u"],R["G"]; T=len(X); Y=np.full((T,200),np.nan,np.float32)
    for k in range(260,T-1-h):
        g=u[k]>=0; v=u[k,g]; y=G[k+1+h,v]/G[k+1,v]-1; q=pd.Series(y).rank().to_numpy(); Y[k,g]=(q-.5)/len(q)-.5
    return Y
def ridge(X,y,lam): F=X.shape[1]; return np.linalg.solve(X.T@X+lam*np.eye(F)*len(X)/12,X.T@y)           # lam relative to a rank's own variance (1/12)
def scores(R,Ro,cols,kind,years):
    """Scores for every session of R in `years`, learned only from sessions whose 21-day result was known before the year began."""
    ix=[R["names"].index(c) for c in cols]; yr=np.array([int(str(d)[:4]) for d in R["dates"]]); Y=rows(R); parts=[]
    if Ro is not None: Yo=rows(Ro); io=[Ro["names"].index(c) for c in cols]; g=np.isfinite(Yo[::3]); parts.append((Ro["X"][::3][:,:,io][g],Yo[::3][g]))
    S_=np.full(R["u"].shape,np.nan,np.float32); info={}
    for y in years:
        k=int(np.argmax(yr>=y)); ks=np.arange(260,k-H-2,3); A=[p[0] for p in parts]; B=[p[1] for p in parts]
        if len(ks): g=np.isfinite(Y[ks]); A.append(R["X"][ks][:,:,ix][g]); B.append(Y[ks][g])
        A=np.concatenate(A); B=np.concatenate(B); t=np.flatnonzero(yr==y); Z=R["X"][t][:,:,ix]; f=lambda m:m.reshape(len(t),200)
        a=b=0
        if kind in("ridge","both"): w=ridge(A,B,.2); a=f(Z.reshape(-1,len(ix))@w); info[y]=w
        if kind in("trees","both"): m=Trees(max_iter=150,learning_rate=.03,max_leaf_nodes=8,min_samples_leaf=2000,l2_regularization=50,random_state=1).fit(A,B); b=f(m.predict(Z.reshape(-1,len(ix))))
        if kind=="both": r=lambda x:pd.DataFrame(x).rank(axis=1,pct=True).to_numpy(); a,b=r(a),r(b)
        S_[t]=np.where(R["u"][t]>=0,a+b,np.nan)
    return S_,info,ix
def link(R,sc,years):
    Y=rows(R); yr=np.array([int(str(d)[:4]) for d in R["dates"]]); ic=np.full(len(Y),np.nan)
    for k in range(260,len(Y)-1-H):
        g=np.isfinite(sc[k])&np.isfinite(Y[k])
        if g.sum()>50 and yr[k] in years: ic[k]=np.corrcoef(pd.Series(sc[k,g]).rank(),Y[k,g])[0,1]
    return f"link {np.nanmean(ic)*100:+.1f} t {nw(ic,H):+.1f} years {[round(float(np.nanmean(ic[yr==y])*100),1) for y in years]}"
def bookrun(a):
    R,sc,st,k0,top=a
    def pick(k): g=np.isfinite(sc[k]); v=R["u"][k,g]; return v[np.argsort(-sc[k,g],kind="stable")][:top]
    return book(R,pick,st,21,None,top,first=k0)
