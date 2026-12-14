"""Cost-aware three-class outcome research; no live orders or promotion."""
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_directional import score
from assistant.kalman_walkforward_v2 import build_samples,nonoverlap,interval

def labels(r,band):
    return np.where(r>band,2,np.where(r<-band,0,1))

def brier(p,y):
    return np.sum((p-np.eye(3)[y])**2,axis=1)

def log_features(p):
    return np.log(np.clip(p,1e-8,1))

def candidates():
    models=[("LOGISTIC",make_pipeline(StandardScaler(),LogisticRegression(C=.1,max_iter=500))),
            ("GRADIENT_BOOSTING",HistGradientBoostingClassifier(max_iter=80,max_leaf_nodes=15,min_samples_leaf=50,l2_regularization=10,random_state=42))]
    missing=[]
    try:
        from xgboost import XGBClassifier
        models.append(("XGBOOST",XGBClassifier(n_estimators=80,max_depth=3,learning_rate=.05,n_jobs=1,random_state=42,eval_metric="mlogloss")))
    except (ImportError,OSError):
        missing.append("XGBOOST")
    try:
        from lightgbm import LGBMClassifier
        models.append(("LIGHTGBM",LGBMClassifier(n_estimators=80,num_leaves=15,learning_rate=.05,n_jobs=1,verbosity=-1,random_state=42)))
    except (ImportError,OSError):
        missing.append("LIGHTGBM")
    return models,missing

def policy(p,means,cost,threshold):
    ev=p@means
    direction=np.where(ev>0,1,-1)
    confidence=np.where(direction==1,p[:,2],p[:,0])
    return np.where((confidence>=threshold)&(abs(ev)>cost)&(confidence>p[:,1]),direction,0)

def feature_blocks(experiment,profile):
    from assistant.kalman_walkforward_v2 import CONFIGS
    blocks={"kalman":(0,4),"momentum_volatility":(4,12),"regime":(12,20)}
    offset=20
    if profile=="ENHANCED":
        for key in CONFIGS[experiment]:
            parts=(("trend_momentum",7),("volatility_candles",17),("structure",6),("volume",3),("time",4)) if key=="SHORT" else ((key,10),)
            for name,size in parts:
                blocks[name]=(offset,offset+size)
                offset+=size
    return blocks

def importance(model,calibrator,x,y,origins,blocks,pv):
    # Circular shifts of whole UTC-day blocks are not required to be iid.
    # Shift contiguous ordered rows together for correlated group perturbation.
    # Descriptive validation sensitivity, not causal importance.
    baseline=float(brier(pv,y).mean())
    rng=np.random.default_rng(42)
    out={}
    if len(x)<100:
        return out
    shifts=rng.integers(max(1,len(x)//10),max(2,9*len(x)//10),size=3)
    for name,(lo,hi) in blocks.items():
        changes=[]
        for shift in shifts:
            altered=x.copy()
            altered[:,lo:hi]=np.roll(x[:,lo:hi],int(shift),axis=0)
            p=calibrator.predict_proba(log_features(model.predict_proba(altered)))
            changes.append(float(brier(p,y).mean())-baseline)
        out[name]=float(np.mean(changes))
    return out

def evaluate(primary,contexts,cost=2.,experiment="ADAPTIVE",margin=1.,classifier="AUTO",explain=False):
    data=build_samples(primary,contexts,experiment)
    n=len(data); matched=sum(r[3] is not None for r in data)
    if n<3000 or matched<1000:
        return {"status":"INSUFFICIENT_DATA","samples":matched,"primary_samples":n}
    results={name:{h:[] for h in range(1,6)} for name in ("V1_FEATURES","ENHANCED")}
    folds=[]
    band=cost+margin
    available,missing=candidates()
    names=[name for name,_ in available]
    if classifier!="AUTO" and classifier not in names:
        return {"status":"CLASSIFIER_UNAVAILABLE","classifier":classifier,"available_classifiers":names,"unavailable_classifiers":missing,"samples":matched}
    for i in range(5):
        start=int(n*(5+i)/10); end=int(n*(6+i)/10)
        c=data[start][0]; stop=data[end][0] if end<n else data[-1][1]+1
        a=data[int(start*.6)][0]; b=data[int(start*.8)][0]
        rows=[r for r in data[:end] if r[3] is not None and (r[0]<c or r[1]<=stop)]
        o=np.array([r[0] for r in rows]); t=np.array([r[1] for r in rows])
        fit=(o<a)&(t<=a); cal=(o>=a)&(o<b)&(t<=b); val=(o>=b)&(o<c)&(t<=c); test=o>=c
        fold={"fold":i+1,"test_start":int(c),"test_end":int(stop),"fit_n":int(fit.sum()),"calibration_n":int(cal.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum()),"models":{}}
        folds.append(fold)
        if min(fit.sum(),cal.sum(),val.sum(),test.sum())<100:
            fold["status"]="INSUFFICIENT_SPLITS"
            continue
        ret=np.array([r[4] for r in rows])
        for name,col in (("V1_FEATURES",2),("ENHANCED",3)):
            x=np.array([r[col] for r in rows]); stats=[]
            fold["models"][name]=stats
            for h in range(5):
                r=ret[:,h]; y=labels(r,band)
                if min(np.bincount(y[fit],minlength=3))<10 or min(np.bincount(y[cal],minlength=3))<10:
                    stats.append({"horizon":h+1,"status":"INSUFFICIENT_CLASSES"})
                    continue
                prior=np.bincount(y[fit],minlength=3)/fit.sum()
                means=np.array([r[fit & (y==j)].mean() for j in range(3)])
                ranked=[]
                for model_name,model in candidates()[0]:
                    if classifier!="AUTO" and model_name!=classifier:
                        continue
                    model.fit(x[fit],y[fit])
                    calibrator=LogisticRegression(C=1,max_iter=500).fit(log_features(model.predict_proba(x[cal])),y[cal])
                    pv=calibrator.predict_proba(log_features(model.predict_proba(x[val])))
                    ranked.append((float(brier(pv,y[val]).mean()),model_name,model,calibrator,pv))
                vb,mname,model,calibrator,pv=min(ranked,key=lambda v:v[0])
                sensitivity=importance(model,calibrator,x[val],y[val],o[val],feature_blocks(experiment,name),pv) if explain else {}
                baseline_val=float(brier(np.tile(prior,(val.sum(),1)),y[val]).mean())
                threshold=None; best=0.
                if vb<baseline_val:
                    for q in (.40,.45,.50,.55,.60,.65,.70,.75,.80):
                        actions=nonoverlap(o[val],policy(pv,means,cost,q),h+1,900)
                        s=score(actions,r[val],cost)
                        if s["signals"]>=30 and s["mean_net_bps_per_origin"]>best:
                            best=s["mean_net_bps_per_origin"]; threshold=q
                p=calibrator.predict_proba(log_features(model.predict_proba(x[test])))
                actions=policy(p,means,cost,threshold) if threshold is not None else np.zeros(test.sum(),dtype=int)
                actions=nonoverlap(o[test],actions,h+1,900)
                gap=brier(p,y[test])-brier(np.tile(prior,(test.sum(),1)),y[test])
                s=score(actions,r[test],cost)
                stats.append({"horizon":h+1,"model":mname,"threshold":threshold,"validation_brier":vb,
                              "validation_baseline_brier":baseline_val,"brier":float(brier(p,y[test]).mean()),
                              "baseline_brier":float(brier(np.tile(prior,(test.sum(),1)),y[test]).mean()),
                              "class_accuracy":float(np.mean(p.argmax(axis=1)==y[test])),
                              "class_counts":np.bincount(y[test],minlength=3).tolist(),
                              "fit_class_mean_bps":means.tolist(),"policy":s,
                              "validation_net_bps_per_origin":best,"validation_feature_sensitivity":sensitivity})
                results[name][h+1].append((o[test],actions,r[test],gap,p,y[test],stats[-1]))
    summary={}
    for name,by_h in results.items():
        summary[name]=[]
        for h,records in by_h.items():
            if not records:
                continue
            o,actions,r,gap,p,y=[np.concatenate([v[j] for v in records]) for j in range(6)]
            actions=nonoverlap(o,actions,h,900)
            s=score(actions,r,cost)
            net=actions*r-cost*(actions!=0)
            wins=sum(v[6]["brier"]<v[6]["baseline_brier"] for v in records)
            positive=sum(v[6]["policy"]["mean_net_bps_per_origin"]>0 for v in records)
            negative=sum(v[6]["policy"]["mean_net_bps_per_origin"]<0 for v in records)
            ci=interval(net,o,900); long_ci=ci["5"]["interval"]
            gate=len(records)==5 and wins>=4 and positive>=4 and negative==0 and s["signals"]>=100 and long_ci is not None and long_ci[0]>0
            importance_keys=set().union(*(v[6]["validation_feature_sensitivity"].keys() for v in records))
            sensitivity={k:float(np.mean([v[6]["validation_feature_sensitivity"][k] for v in records if k in v[6]["validation_feature_sensitivity"]])) for k in sorted(importance_keys)}
            summary[name].append({"horizon":h,"folds":len(records),"n":len(o),
                "brier":float(brier(p,y).mean()),"brier_gap":float(gap.mean()),
                "class_accuracy":float(np.mean(p.argmax(axis=1)==y)),
                "class_counts":np.bincount(y,minlength=3).tolist(),"validation_feature_sensitivity":sensitivity,
                "baseline_wins":wins,"positive_folds":positive,"negative_folds":negative,
                "policy":s,"net_interval_by_block_days":ci,
                "brier_gap_interval_by_block_days":interval(gap,o,900),
                "cost_sensitivity":[{"cost_bps":v,**score(actions,r,v)} for v in sorted(set([0.,1.,2.,5.,10.,float(cost)]))],
                "research_gate":"PASS_DESCRIPTIVE" if gate else "REJECT"})
    return {"status":"RESEARCH_ONLY","version":"directional-v2","experiment":experiment,"samples":matched,
            "primary_samples":n,"cost_bps":cost,"margin_bps":margin,"label_band_bps":band,
            "classifier":classifier,"available_classifiers":names,"feature_importance_enabled":explain,"class_order":["DOWN","NEUTRAL","UP"],"unavailable_classifiers":missing,"folds":folds,"summary":summary,
            "note":"Three-class labels use close-to-close movement beyond cost plus margin. Expected movement approximated using fit-only unconditional class means. Validation selects calibrated model and threshold; test signals non-overlapping per horizon. Multiclass Brier is sum across three classes, not comparable to binary Brier. Feature sensitivity is mean validation Brier increase after group-wise circular shifts; not causal importance or test-based selection. Block intervals exploratory; no multiple-testing correction, executable P&L or live promotion."}
