# Price of the oldest gold fund (GOLDBEES) and the overnight fund, 2007 to today, splits taken out.
import glob,io,os,zipfile,sqlite3; from multiprocessing import Pool; import pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""
def one(p):
    with zipfile.ZipFile(p) as z: df=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
    df.columns=[c.strip() for c in df.columns]; d=os.path.basename(p)[3:11]; out={"d":f"{d[:4]}-{d[4:6]}-{d[6:]}"}
    for s in("GOLDBEES","LIQUIDBEES"):
        x=df[(df["SYMBOL"].str.strip()==s)&(df["SERIES"].str.strip()=="EQ")]
        if len(x): out[s]=float(x["CLOSE"].iloc[0]); out[s+"_open"]=float(x["OPEN"].iloc[0]); out[s+"_money"]=float(x["TOTTRDVAL"].iloc[0])
    return out
if __name__=="__main__":
    with Pool(3) as q: a=pd.DataFrame(q.map(one,sorted(glob.glob(S+"/labanc/raw/*.zip")),chunksize=32)).set_index("d").sort_index()
    z=[a]
    for db in("labold","labroot"):
        c=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); f=pd.read_sql_query("select date d,open,close,turnover from daily_bars where symbol='GOLDBEES' and series='EQ'",c).set_index("d").astype(float); f.columns=["GOLDBEES_open","GOLDBEES","GOLDBEES_money"]; z.append(f)
    g=pd.concat(z).sort_index(); g=g[~g.index.duplicated(keep="last")]; p=g["GOLDBEES"].dropna(); r=p.pct_change(); print("big moves",r[r.abs()>.08].round(3).to_dict())
    r[r<-.9]=p[r<-.9]*100/p.shift(1)[r<-.9]-1; r=r.fillna(0); day=(g["GOLDBEES"]/g["GOLDBEES_open"]-1).reindex(p.index).clip(-.1,.1); pd.DataFrame({"ret":r,"day":day,"money":g["GOLDBEES_money"].reindex(p.index)}).to_pickle(S+"/swhy/gold.pkl"); n=(1+r).cumprod(); print(len(p),p.index[0],p.index[-1],"a year %.1f%%"%((n.iloc[-1]**(250/len(n))-1)*100),"worst fall %.0f%%"%((n/n.cummax()-1).min()*100)); y=n.groupby(n.index.str[:4]).last(); print((y.pct_change()*100).round(0).to_dict())
