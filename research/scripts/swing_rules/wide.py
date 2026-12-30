import os,sys,pickle; S=__import__("os").environ["LAB_TESTS"]+""; db=sys.argv[1]; os.environ["TRADELAB_ROOT"]=S+"/"+db; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); import sqlite3
from tradelab.momentum import _panel,_wide
con=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); con.row_factory=sqlite3.Row; ret,turn,opn,cls=_wide(_panel(con)); pickle.dump((ret,turn,opn,cls),open(f"{S}/swhy/wide_{db}.pkl","wb")); print(db,ret.shape,ret.index[0],ret.index[-1])
