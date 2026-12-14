"""Feature selection on past-only folds; fixed full comparator and bounded ablations."""
import numpy as np
from sklearn.base import clone
from sklearn.linear_model import LogisticRegression
from assistant.kalman_directional_v2 import candidates,labels,brier,log_features,policy,feature_blocks
from assistant.kalman_directional import score
from assistant.kalman_walkforward_v2 import build_samples,nonoverlap,interval

def checked_blocks(experiment,width):
    blocks=feature_blocks(experiment,"ENHANCED")
    columns=[i for lo,hi in blocks.values() for i in range(lo,hi)]
    if columns!=list(range(width)):
        raise ValueError("Feature layout does not match model input width")
    return blocks

def correlation(x,blocks):
    # Fit data only. Report strongest absolute cross-group Pearson correlation.
    with np.errstate(divide="ignore",invalid="ignore"):
        corr=np.abs(np.corrcoef(x,rowvar=False))
    corr=np.nan_to_num(corr,nan=0.,posinf=0.,neginf=0.)
    out=[]
    for i,(a,(lo,hi)) in enumerate(blocks.items()):
        for b,(l2,h2) in list(blocks.items())[i+1:]:
            v=float(corr[lo:hi,l2:h2].max())
            if v>=.85:
                out.append({"a":a,"b":b,"max_abs_correlation":v})
    return sorted(out,key=lambda v:-v["max_abs_correlation"])

def configurations(blocks):
    full=tuple(blocks)
    # Fixed search space; no test-driven feature removal.
    variants={"FULL":full}
    for key in full:
        variants["DROP_"+key]=tuple(k for k in full if k!=key)
    return variants

def fit_variant(model,x,y,fit,cal,val,columns):
    z=x[:,columns]
    model=clone(model).fit(z[fit],y[fit])
    calibrator=LogisticRegression(C=1,max_iter=500).fit(log_features(model.predict_proba(z[cal])),y[cal])
    p=calibrator.predict_proba(log_features(model.predict_proba(z[val])))
    return float(brier(p,y[val]).mean()),model,calibrator,p

def evaluate(primary,contexts,cost=2.,experiment="ADAPTIVE_M5_H1",margin=1.,classifier="XGBOOST",horizon=5):
    data=build_samples(primary,contexts,experiment)
    n=len(data); matched=sum(r[3] is not None for r in data)
    models=dict(candidates()[0])
    if classifier not in models:
        return {"status":"CLASSIFIER_UNAVAILABLE","classifier":classifier}
    if n<3000 or matched<1000:
        return {"status":"INSUFFICIENT_DATA","samples":matched,"primary_samples":n}
    width=next(len(r[3]) for r in data if r[3] is not None)
    blocks=checked_blocks(experiment,width)
    variants=configurations(blocks)
    folds=[]; records={"FULL":[],"SELECTED":[]}
    for i in range(5):
        start=int(n*(5+i)/10); end=int(n*(6+i)/10)
        c=data[start][0]; stop=data[end][0] if end<n else data[-1][1]+1
        a=data[int(start*.6)][0]; b=data[int(start*.8)][0]
        rows=[r for r in data[:end] if r[3] is not None and (r[0]<c or r[1]<=stop)]
        o=np.array([r[0] for r in rows]); t=np.array([r[1] for r in rows])
        fit=(o<a)&(t<=a); cal=(o>=a)&(o<b)&(t<=b); val=(o>=b)&(o<c)&(t<=c); test=o>=c
        fold={"fold":i+1,"test_start":int(c),"test_end":int(stop),"test_n":int(test.sum())}
        folds.append(fold)
        if min(fit.sum(),cal.sum(),val.sum(),test.sum())<100:
            fold["status"]="INSUFFICIENT_SPLITS"; continue
        x=np.array([r[3] for r in rows]); r=np.array([row[4][horizon-1] for row in rows]); y=labels(r,cost+margin)
        if min(np.bincount(y[fit],minlength=3))<10 or min(np.bincount(y[cal],minlength=3))<10:
            fold["status"]="INSUFFICIENT_CLASSES"; continue
        prior=np.bincount(y[fit],minlength=3)/fit.sum()
        means=np.array([r[fit & (y==j)].mean() for j in range(3)])
        baseline_val=float(brier(np.tile(prior,(val.sum(),1)),y[val]).mean())
        base_test=brier(np.tile(prior,(test.sum(),1)),y[test])
        fitted={}
        for name,groups in variants.items():
            cols=[j for k in groups for j in range(*blocks[k])]
            fitted[name]=(cols,fit_variant(models[classifier],x,y,fit,cal,val,cols))
        full=fitted["FULL"][1][0]
        best=min(fitted,key=lambda k:fitted[k][1][0])
        # Minimum absolute validation Brier improvement to justify a change.
        chosen=best if fitted[best][1][0]<full-.0005 else "FULL"
        fold.update({"status":"RESEARCH_ONLY","selected":chosen,"selected_groups":list(variants[chosen]),
                     "validation_brier":{k:v[1][0] for k,v in fitted.items()},
                     "fit_correlations":correlation(x[fit],blocks),"models":{}})
        for name,key in (("FULL","FULL"),("SELECTED",chosen)):
            cols,(vb,model,calibrator,pv)=fitted[key]
            threshold=None; best_net=0.
            if vb<baseline_val:
                for q in (.40,.45,.50,.55,.60,.65,.70,.75,.80):
                    actions=nonoverlap(o[val],policy(pv,means,cost,q),horizon,900)
                    s=score(actions,r[val],cost)
                    if s["signals"]>=30 and s["mean_net_bps_per_origin"]>best_net:
                        best_net=s["mean_net_bps_per_origin"]; threshold=q
            p=calibrator.predict_proba(log_features(model.predict_proba(x[test][:,cols])))
            actions=policy(p,means,cost,threshold) if threshold is not None else np.zeros(test.sum(),dtype=int)
            actions=nonoverlap(o[test],actions,horizon,900)
            gap=brier(p,y[test])-base_test
            fold["models"][name]={"threshold":threshold,"validation_brier":vb,"brier":float(brier(p,y[test]).mean()),
                "brier_gap":float(gap.mean()),"policy":score(actions,r[test],cost)}
            records[name].append((o[test],actions,r[test],gap,p,y[test]))
    summary={}
    for name,rec in records.items():
        if not rec: continue
        o,actions,r,gap,p,y=[np.concatenate([v[j] for v in rec]) for j in range(6)]
        actions=nonoverlap(o,actions,horizon,900)
        net=actions*r-cost*(actions!=0)
        s=score(actions,r,cost)
        offset=0; fold_net=[]
        for v in rec:
            length=len(v[0]); fold_net.append(float(net[offset:offset+length].mean())); offset+=length
        wins=sum(v[3].mean()<0 for v in rec); pos=sum(v>0 for v in fold_net); neg=sum(v<0 for v in fold_net)
        ci=interval(net,o,900); long_ci=ci["5"]["interval"]
        gate=len(rec)==5 and wins>=4 and pos>=4 and neg==0 and s["signals"]>=100 and long_ci is not None and long_ci[0]>0
        summary[name]={"folds":len(rec),"n":len(o),"brier":float(brier(p,y).mean()),"brier_gap":float(gap.mean()),
                       "baseline_wins":int(wins),"positive_folds":pos,"negative_folds":neg,"policy":s,
                       "net_interval_by_block_days":ci,"research_gate":"PASS_DESCRIPTIVE" if gate else "REJECT"}
    paired=None
    if records["FULL"] and records["SELECTED"]:
        full_gap=np.concatenate([v[3] for v in records["FULL"]])
        selected_gap=np.concatenate([v[3] for v in records["SELECTED"]])
        origins=np.concatenate([v[0] for v in records["FULL"]])
        paired={"brier_difference":float((selected_gap-full_gap).mean()),"interval":interval(selected_gap-full_gap,origins,900)}
    return {"status":"RESEARCH_ONLY","version":"feature-selection-v1","classifier":classifier,"experiment":experiment,
            "horizon":horizon,"samples":matched,"primary_samples":n,"cost_bps":cost,"margin_bps":margin,
            "feature_width":width,"feature_blocks":{k:list(v) for k,v in blocks.items()},"folds":folds,"summary":summary,
            "paired":paired,"note":"Full and selected models share test origins. Single-group ablations chosen using validation only, with minimum .0005 Brier improvement. Correlations use fit only. Reused historical periods are exploratory; no live promotion or executable P&L."}
