import sys,os,json,time; os.environ["TRADELAB_OFFLINE"]="1"; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); S=__import__("os").environ["LAB_TESTS"]+""
from tradelab import simulator as sim, momentum, research_edge, own_strength, momentum_book
if __name__=="__main__":
    src=f"{S}/labroot/data/tradelab.sqlite"; a=time.time(); r=sim.run_all(src,sim.starts(src)); json.dump(r,open(S+"/swhy/breaks_rows.json","w")); json.dump(sim.summary(r),open(S+"/swhy/breaks_sum.json","w"),indent=1); print("done",len(r),"replays",round(time.time()-a),"s, money errors",sum(x["n_problems"] for x in r))
