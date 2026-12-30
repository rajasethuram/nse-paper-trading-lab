import sys,pickle,time; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
import numpy as np,pandas as pd
from tradelab import own_strength as o
def load(first=None):
    W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); N=pd.read_pickle(S+"/swhy/nifty_long.pkl"); dates=np.array(W[0].index).astype(str)
    if first:
        lo=max(0,int(np.searchsorted(dates,first))-o.FIRST-25); W=[x.iloc[lo:] for x in W]
    keep=(W[1].fillna(0)>0).any(); W=[x.loc[:,keep] for x in W]; W=[x.reindex(columns=W[0].columns) for x in W]
    return W,N
