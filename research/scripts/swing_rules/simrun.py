import os,sys,json,time; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,S+"/simcode"); os.environ["TRADELAB_ROOT"]=S+"/labroot"; os.environ["TRADELAB_OFFLINE"]="1"
from tradelab import simulator as s
if __name__=="__main__":
    src=S+"/labroot/data/tradelab.sqlite"; t=time.time(); st=s.starts(src); print(len(st),st,flush=True)
    rows=s.run_all(src,st,workers=4); json.dump(rows,open(S+"/swhy/simrows.json","w")); r=s.summary(rows); json.dump(r,open(S+"/swhy/break_new.json","w"),indent=1); print(json.dumps(r,indent=1)); print("took",round(time.time()-t))
