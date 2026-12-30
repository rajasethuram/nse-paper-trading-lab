# second round: a stop order inside the crash day, sizes by risk, four parts, a calm second group
from base import *
import inspect
from multiprocessing import Pool
src=inspect.getsource(o.book).replace("def book(","def book3(").replace("idle: np.ndarray | None = None)","idle: np.ndarray | None = None, dip: float = 0.0, weigh=None)")
def sub(a,b):
    global src
    assert src.count(a)==1,(src.count(a),a); src=src.replace(a,b)
# the stop order: rises of the day are replaced by the way to the stop price, the rest of the day the money is unused
sub("""            grown = w * (1 + t.r[k + 1]), cash * (1 + L[k + 1]), au * (1 + G[k + 1])
            out[k + 1], (w, cash, au) = (grown[0].sum() + grown[1] + grown[2]) / (w.sum() + cash + au) - 1, grown
""","""            grown = w * (1 + t.r[k + 1]), cash * (1 + L[k + 1]), au * (1 + G[k + 1])
            if dip:
                h = np.flatnonzero((w > 1e-9) & (t.hit[k + 1]))
                if len(h):
                    got = (w[h] * t.at[k + 1, h]).sum() * (1 - cost)
                    grown[0][h] = 0
                    grown = grown[0], grown[1] + got, grown[2]
                    gone.update(h.tolist())
            out[k + 1], (w, cash, au) = (grown[0].sum() + grown[1] + grown[2]) / (w.sum() + cash + au) - 1, grown
""")
sub("            want[names] = f * (1 - part) / top\n","            want[names] = f * (1 - part) * (weigh(k, names) if weigh else 1 / top)\n")
sub("        w, au = keep * t.day[k + 1], au * (1 + G[k + 1])\n","""        if dip:
            h = np.flatnonzero((keep > 1e-9) & t.hit[k + 1])
            if len(h):
                cash += (keep[h] * t.at[k + 1, h] / t.night[k + 1, h]).sum() * (1 - cost)
                keep = keep.copy(); keep[h] = 0
                gone.update(h.tolist())
        w, au = keep * t.day[k + 1], au * (1 + G[k + 1])
""")
exec(compile(src,"book3","exec"),o.__dict__)
class T(o.Tables):
    calm=False
    def own(self,k,top=20):
        if not self.calm: return super().own(k,top)
        u=self.largest(k); return u[np.argsort(self.r[k-o.YEAR+1:k+1][:,u].std(0),kind="stable")][:top]
W,N=load(); t=T(*W,N); D=t.dates; r=t.r; z=np.load(S+"/twin/lows.npz"); full=pickle.load(open(S+"/swhy/wide_names.pkl","rb"))[1]; LOW=pd.DataFrame(z["low"],index=full.index,columns=full.columns)[t.names].to_numpy(); assert LOW.shape==r.shape,(LOW.shape,r.shape)
low=(1+r)*LOW; night=t.night      # lowest and first price of the day against yesterday's close
G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(D)["ret"].fillna(0).to_numpy(); I=np.full(len(D),.0516/250)
def orders(x,slip=.005):
    """a stop order x below yesterday's close: sold at the open if that is lower, else at the stop price, both with a worse price; a day with one single price (locked) sells nothing"""
    hit=np.nan_to_num(low,nan=9)<=1-x; locked=np.isclose(LOW,1)&np.isclose(night,1+r,atol=2e-4)
    t.hit=hit&~locked; t.at=np.where(night<=1-x,night,1-x)*(1-slip)
ALL={}
for x in (.06,.07,.08,.10,.12): ALL[f"stop order {x*100:.0f}% in the day"]=dict(dip=x)
ALL["stop order 8%, price 2% worse"]=dict(dip=.08,slip=.02)
vol=lambda k,p,d=252:r[k-d+1:k+1][:,p].std(0)
def inv(k,p,d=252,cap=2.0):
    v=1/np.maximum(vol(k,p,d),.005); v/=v.sum(); v=np.minimum(v,cap/len(p)); return v/v.sum()
ALL["less in wild stocks (year)"]=dict(w=lambda k,p:inv(k,p)); ALL["less in wild stocks (60 days)"]=dict(w=lambda k,p:inv(k,p,60)); ALL["half-way less in wild stocks"]=dict(w=lambda k,p:(inv(k,p)+1/len(p))/2)
ALL["four parts"]=dict(parts=4); ALL["calm group alone"]=dict(calm=1); ALL["calm group 25%"]=dict(mix=.25); ALL["calm group 50%"]=dict(mix=.5)
def run(v,s,calm=False):
    t.calm=calm; kw={}
    if v.get("dip"): orders(v["dip"],v.get("slip",.005)); kw["dip"]=v["dip"]
    if v.get("w"): kw["weigh"]=v["w"]
    st=[s,(s+5)%21,(s+10)%21,(s+16)%21] if v.get("parts")==4 else [s,(s+10)%21]
    return np.mean([o.book3(t,q,True,gold=G,part=.25,idle=I,**kw) for q in st],0)
def one(a):
    n,s=a; v=ALL.get(n,{})
    if n=="old code": t.calm=False; return (o.book(t,s,True,gold=G,part=.25,idle=I)+o.book(t,(s+10)%21,True,gold=G,part=.25,idle=I))/2
    if v.get("calm"): return run(v,s,True)
    if v.get("mix"): return (1-v["mix"])*run({},s)+v["mix"]*run({},s,True)
    return run(v,s)
def show(names,R,jobs,starts):
    h=np.arange(len(D))>=o.FIRST+21; dd=D[h]; per={"2007-06.2016":dd<"2016-07","07.2016-2026":dd>="2016-07","all":dd>""}; base=np.array([R[jobs.index(("as now",s))] for s in starts])[:,h]
    for n in names:
        x=np.array([R[jobs.index((n,s))] for s in starts])[:,h]; line=[]
        for p,g in per.items():
            q=o.numbers(x[:,g]); qb=o.numbers(base[:,g]); al,tt=o.beyond(x[:,g].mean(0),base[:,g].mean(0)) if np.abs(x-base).max()>1e-9 else (0,0); wd=np.median(np.percentile(x[:,g],1,axis=1))*100; md=np.median(x[:,g].min(1))*100
            line.append(f"{p}: {q['a_year_pct']:5.1f} ({q['a_year_pct']-qb['a_year_pct']:+.1f}) fall {q['worst_fall_pct']:.1f} sh {q['sharpe']:.2f} 1%day {wd:.2f} worst {md:.1f} t{tt:+.1f}")
        ys=[y for y in ("2022","2023","2024","2025","2026") if np.prod(1+x.mean(0)[[d[:4]==y for d in dd]])>np.prod(1+base.mean(0)[[d[:4]==y for d in dd]])]
        print(f"{n:30}"+" | ".join(line)+f" | better in {len(ys)} of the last 5",flush=True)
if __name__=="__main__":
    a=time.time(); step=int(sys.argv[1]); want=sys.argv[2].split(","); names=["as now"]+[n for n in ["old code",*ALL] if any(z in n for z in want)]; starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    np.savez_compressed(S+f"/twin/{sys.argv[3]}.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); show(names,R,jobs,starts); print(round(time.time()-a),"s")
