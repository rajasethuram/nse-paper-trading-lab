import os,sys,time,cProfile,pstats; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); os.environ["TRADELAB_ROOT"]=S+"/labroot"; os.environ["TRADELAB_OFFLINE"]="1"
from tradelab import simulator as s
src=S+"/labroot/data/tradelab.sqlite"; t=time.time(); s._fresh(src,"2025-01-10",122); print("load",round(time.time()-t,1)); p=cProfile.Profile(); p.enable(); t=time.time(); r=s.replay(src,"2025-01-10"); p.disable(); print("replay",round(time.time()-t,1),{k:v for k,v in r.items() if k!="navs" and len(str(v))<200})
pstats.Stats(p).sort_stats("cumulative").print_stats(28)
