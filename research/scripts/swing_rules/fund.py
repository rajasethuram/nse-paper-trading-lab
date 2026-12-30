# Company facts from the quarterly results, known only from the filing time on (a filing after 16:30 counts for the next session). Values stay valid until the next filing, at most 130 days.
import json,re,sys,pickle,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""
TAG=dict(sales=("RevenueFromOperations",),income=("Income",),other=("OtherIncome",),interest=("FinanceCosts","InterestExpended"),dep=("DepreciationDepletionAndAmortisationExpense",),pbt=("ProfitBeforeTax","ProfitLossFromOrdinaryActivitiesBeforeTax"),pbx=("ProfitBeforeExceptionalItemsAndTax",),once=("ExceptionalItemsBeforeTax","ExceptionalItems"),profit=("ProfitLossForPeriod","ProfitLossForThePeriod"),cap=("PaidUpValueOfEquityShareCapital",),face=("FaceValueOfEquityShareCapital",),equity=("I:Equity","I:EquityAttributableToOwnersOfParent"),assets=("I:Assets",),debt1=("I:BorrowingsNoncurrent",),debt2=("I:BorrowingsCurrent",),staff=("EmployeeBenefitExpense",))
OLD=(("sales",r"^\W*(\(?[a-z0-9]\)?[ .)]*)?(net sales|revenue from operation|income from operation|interest earned|total income from operation|total revenue from operation)"),("income",r"^\W*total (income|revenue)"),("other",r"^\W*other income"),("interest",r"(finance cost|interest expended)"),("dep",r"^\W*depreciation"),("pbx",r"profit.*before (exceptional|tax and exceptional)"),("once",r"^\W*exceptional items"),("pbt",r"profit.*before tax"),("profit",r"(net profit|profit).*(for the period|for period|after tax)"),("cap",r"paid.?up (value of )?equity"),("face",r"face value"))
def one(r):
    v=r["v"]; o={}
    if v.get("html"):
        for n,p in OLD:
            for k,x in v.items():
                if x is not None and re.search(p,k.lower()): o[n]=x*(1 if n=="face" else 1e5); break
    else:
        for n,g in TAG.items():
            for k in g:
                if v.get(k) is not None: o[n]=v[k]; break
        if v.get("InterestEarned") is not None and not v.get("RevenueFromOperations"): o["sales"]=v.get("Income") or v["InterestEarned"]; o["isbank"]=1
    return dict(symbol=r["s"],q=r["q"],when=r["w"],cons=bool(r["cons"]),old=bool(v.get("html")),**o)
def table(extra=()):
    rows=[one(json.loads(l)) for f in [f"{S}/ins/res_{i}.jsonl" for i in range(3)]+[f"{S}/ins/ext_{i}.jsonl" for i in range(2)]+list(extra) for l in open(f) if l.endswith("\n")]; t=pd.DataFrame(rows); t["q"]=pd.to_datetime(t.q); t["when"]=pd.to_datetime(t.when)
    for c in list(TAG)+["isbank"]:
        if c not in t: t[c]=np.nan
    t["pbx"]=t.pbx.fillna(t.pbt-t.once.fillna(0)); t["pbt"]=t.pbt.fillna(t.pbx+t.once.fillna(0)); return t.sort_values(["symbol","q","when"]).drop_duplicates(["symbol","q","cons"])
def facts(t):
    """Per filing: comparisons with the same quarter of the year before (same basis only) and with the usual surprise of the company."""
    out=[]
    for (s,_),g in t.groupby(["symbol","cons"]):
        g=g.set_index("q").sort_index(); g=g[~g.index.duplicated()]; full=g.reindex(pd.date_range(g.index[0],g.index[-1],freq="QE")); ya=full.shift(4); sc=ya.sales.abs().where(ya.sales.abs()>1e6)
        f=pd.DataFrame(index=full.index); f["sales_g"]=(full.sales/sc-1).clip(-1,3); f["profit_g"]=((full.pbx-ya.pbx)/sc).clip(-1,1); ch=full.pbx-ya.pbx; sd=ch.rolling(8,min_periods=4).std().shift(1); f["surprise"]=(ch/sd).clip(-6,6); cs=full.sales-ya.sales; f["sales_surprise"]=(cs/cs.rolling(8,min_periods=4).std().shift(1)).clip(-6,6)
        f["margin"]=(full.pbx/full.sales.where(full.sales>1e6)).clip(-1,1); f["margin_ch"]=f.margin-(ya.pbx/sc).clip(-1,1); f["loss"]=(full.profit<0).astype(float).where(full.profit.notna()); f["faster"]=f.sales_g-f.sales_g.shift(1); f["profit_faster"]=f.profit_g-f.profit_g.shift(1)
        f["interest"]=(full.interest/(full.pbx+full.interest).where(lambda x:x>0)).clip(0,3); f["other_share"]=(full.other/full.pbx.where(full.pbx>0)).clip(0,2); ttm=full.profit.rolling(4,min_periods=4).sum(); f["ttm"]=ttm.fillna(full.profit*4); f["ttm_sales"]=full.sales.rolling(4,min_periods=4).sum().fillna(full.sales*4); f["shares"]=full.cap/full.face.where(full.face>0); eq=full.equity.ffill(limit=2); f["roe"]=(f.ttm/eq.where(eq>0)).clip(-1,1.5); f["debt"]=((full.debt1.fillna(0)+full.debt2.fillna(0))/full.equity.where(full.equity>0)).where(full.equity.notna()).ffill(limit=2).clip(0,10)
        prof=full.profit; f["steady"]=((prof>prof.shift(4)).astype(float).where(prof.shift(4).notna())).rolling(4,min_periods=4).mean(); f["symbol"],f["cons"],f["when"],f["q"]=s,_,full.when,full.index; out.append(f[full.when.notna()])
    return pd.concat(out,ignore_index=True)
NAMES=["sales_g","profit_g","surprise","sales_surprise","margin","margin_ch","loss","faster","profit_faster","interest","other_share","roe","debt","steady"]
def panel(f,dates,cols,G,close):
    """Fact -> array days x stocks. Group figures count; a company without them is taken as it files."""
    days=pd.to_datetime(dates); ci={s:i for i,s in enumerate(cols)}; f=f[f.symbol.isin(ci)].sort_values(["when","cons"]); pos=np.searchsorted(days.values,(f.when+pd.Timedelta(hours=7.5)).dt.normalize().values); f=f.assign(i=pos,c=f.symbol.map(ci)); f=f[f.i<len(days)]; main=f.groupby("symbol").cons.transform("max"); T,n=len(days),len(cols); P={}
    age=np.full((T,n),np.nan); age[f.i,f.c]=f.i; 
    for k in NAMES: a=np.full((T,n),np.nan); x=f[f[k].notna()]; a[x.i,x.c]=x[k]; P[k]=pd.DataFrame(a).ffill(limit=90).to_numpy()
    for k,num in(("earn_yield","ttm"),("sales_yield","ttm_sales")):
        a=np.full((T,n),np.nan); x=f[f[num].notna()&f.shares.notna()&(f.shares>0)]; cap=x.shares.to_numpy()*close[x.i,x.c]; a[x.i,x.c]=x[num].to_numpy()/np.where(cap>0,cap,np.nan)*G[x.i,x.c]; P[k]=np.clip(pd.DataFrame(a).ffill(limit=90).to_numpy()/G,-1,20)
    return P
