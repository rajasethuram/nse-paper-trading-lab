import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swingml import *; from multiprocessing import Pool
db=sys.argv[1]; R=pickle.load(open(f"{S}/swhy/feat_{db}.pkl","rb")); Ro=pickle.load(open(f"{S}/swhy/feat_labold.pkl","rb")) if db=="labroot" else None; years=[2018,2019] if db=="labold" else [2021,2022,2023,2024,2025,2026]
price=[n for n in R["names"] if not n.startswith("b_") and n not in("boss_buys","boss_buys_q","boss_sells","owner_buys","owner_sells","seized","pledged","reaction","days_since")]; biz=[n for n in R["names"] if n.startswith("b_")]+["reaction","days_since"]; ins=["boss_buys","boss_buys_q","boss_sells","owner_buys","owner_sells","seized","pledged"]
sets={"price facts":price}
if len(sys.argv)>2: sets={"price facts":price,"business facts":biz,"price + business":price+biz,"everything":price+biz+ins}
yr=np.array([int(str(d)[:4]) for d in R["dates"]]); k0=int(np.argmax(yr>=years[0])); k0=max(k0,260)
if __name__=="__main__":
    t0=time.time(); print("=====",db,"trained on the years before, tested",years); im=R["names"].index("mom12"); sm=np.where(R["u"]>=0,R["X"][:,:,im],np.nan); ref=None
    with Pool(3) as q:
        def go(nm,sc):
            global ref
            X=np.array(q.map(bookrun,[(R,sc,s,k0,20) for s in range(0,21,3)])); m=show(nm,R,X,k0+21,ref); ref=m if ref is None else ref
        print("  12-month rise:",link(R,sm,years)); go("momentum (now)",sm)
        for a,c in sets.items():
            for kind in("ridge","trees","both"):
                sc,info,ix=scores(R,Ro,c,kind,years); print(f"  {a}, {kind}:",link(R,sc,years),round(time.time()-t0),"s"); go(f"{a}, {kind}",sc)
                if kind=="ridge": w=np.mean([info[y] for y in info],0); o=np.argsort(-np.abs(w))[:12]; print("     strongest:",{c[i]:round(float(w[i]),3) for i in o})
