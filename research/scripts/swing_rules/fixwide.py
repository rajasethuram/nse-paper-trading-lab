# Put the corrected split list and the gap rule of the live book into the 20-year table.
import sys,json,pickle,numpy as np,pandas as pd; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.data.corp_actions import factor; S=__import__("os").environ["LAB_TESTS"]+""
ret,turn,opn,cls=pickle.load(open(S+"/swhy/wide_crash.pkl","rb")); print(ret.shape, type(ret.index[0]), ret.index[0])
A=json.load(open(S+"/labanc/actions.json"))
for i in "1234": A+=json.load(open(f"{S}/labanc/acts_{i}.json"))
print(len(A),A[0])
g={}
for x in A:
    f=factor(x[2] or "")
    if f and x[1] and x[1]!="-": g.setdefault((x[0],pd.to_datetime(x[1],format="%d-%b-%Y").strftime("%Y-%m-%d")),{})[x[2].strip()]=f
F={k:float(np.prod(list(v.values()))) for k,v in g.items()}
days=np.array(ret.index).astype(str); col={s:j for j,s in enumerate(ret.columns)}; R=ret.to_numpy().copy(); O=opn.to_numpy(); C=cls.to_numpy(); P=pd.DataFrame(C).ffill(limit=30).shift(1).to_numpy()
M=turn.rolling(126,min_periods=100).mean().to_numpy(); rank=(-np.where(np.isfinite(M),M,-1)).argsort(1).argsort(1)
ch=[]; used=set()
for (s,d),f in F.items():
    j=col.get(s); k=np.searchsorted(days,d)
    if j is None or k>=len(days): continue
    if not(np.isfinite(P[k,j]) and np.isfinite(O[k,j]) and np.isfinite(C[k,j])): continue
    if abs(O[k,j]/(P[k,j]*f)-1)>.3: continue
    new=C[k,j]/(P[k,j]*f)-1; used.add((k,j))
    if abs(new-np.nan_to_num(R[k,j]))>.01: ch.append((days[k],s,"notice",round(float(np.nan_to_num(R[k,j])),3),round(float(new),3),int(rank[k,j]))); R[k,j]=new
gap=np.argwhere((O<.75*P)&(C<.85*P)&np.isfinite(R)); n=0
for k,j in gap:
    if (k,j) in used: continue
    new=0.0; old=float(np.nan_to_num(R[k,j]));
    if abs(old)<.15: continue 
    if abs(new-old)>.01: ch.append((days[k],ret.columns[j],"gap",round(old,3),round(float(new),3),int(rank[k,j]))); R[k,j]=new; n+=1
print("changed",len(ch),"of these by gap",n); top=[c for c in sorted(ch) if c[5]<260]; print("among the 260 most traded:",len(top)); print(*[(str(a),)+tuple(b) for a,*b in top],sep="\n")
out=ret.copy(); out.iloc[:,:]=R; pickle.dump((out,turn,opn,cls),open(S+"/swhy/wide_fixed.pkl","wb"))
