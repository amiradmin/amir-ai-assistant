"""Matched four-classifier ensemble research; validation-only weighting and policy selection."""
import numpy as np
from sklearn.linear_model import LogisticRegression
from assistant.kalman_directional_v2 import candidates,labels,brier,log_features,policy
from assistant.kalman_directional import score
from assistant.kalman_walkforward_v2 import build_samples,nonoverlap,interval

def mixtures(p,weights):
    # p: model, origin, class. Votes are class frequencies, not calibrated probabilities.
    votes=np.eye(3)[p.argmax(axis=2)]
    return {"EQUAL":p.mean(axis=0),"WEIGHTED":np.einsum("m,mnc->nc",weights,p),
            "VOTE":votes.mean(axis=0)}

def validation_weights(p,y):
    # Shrink toward equal weights; select only among a small predetermined grid.
    losses=np.array([brier(v,y).mean() for v in p])
    equal=np.full(len(p),1/len(p))
    choices=[equal]
    for temperature in (.01,.05,.1):
        w=np.exp(-(losses-losses.min())/temperature); w/=w.sum()
        choices.append(.5*equal+.5*w)
    return min(choices,key=lambda w:brier(np.einsum("m,mnc->nc",w,p),y).mean())

def agreed_actions(p,member_p,means,cost,threshold,agreement):
    actions=policy(p,means,cost,threshold)
    vote=member_p.argmax(axis=2)
    support=np.where(actions==1,(vote==2).mean(axis=0),(vote==0).mean(axis=0))
    return np.where(support>=agreement,actions,0)

def evaluate(primary,contexts,cost=2.,experiment="ADAPTIVE_M5_H1",margin=1.):
    data=build_samples(primary,contexts,experiment)
    n=len(data); matched=sum(r[3] is not None for r in data)
    models,missing=candidates()
    member_names=[name for name,_ in models]
    if missing:
        return {"status":"CLASSIFIER_UNAVAILABLE","missing":missing,"samples":matched}
    if n<3000 or matched<1000:
        return {"status":"INSUFFICIENT_DATA","samples":matched,"primary_samples":n}
    names=member_names+["EQUAL","WEIGHTED","VOTE","CONSENSUS"]
    records={name:{h:[] for h in range(1,6)} for name in names}
    folds=[]
    for i in range(5):
        start=int(n*(5+i)/10); end=int(n*(6+i)/10)
        c=data[start][0]; stop=data[end][0] if end<n else data[-1][1]+1
        a=data[int(start*.6)][0]; b=data[int(start*.8)][0]
        rows=[r for r in data[:end] if r[3] is not None and (r[0]<c or r[1]<=stop)]
        o=np.array([r[0] for r in rows]); t=np.array([r[1] for r in rows])
        fit=(o<a)&(t<=a); cal=(o>=a)&(o<b)&(t<=b); val=(o>=b)&(o<c)&(t<=c); test=o>=c
        fold={"fold":i+1,"test_start":int(c),"test_end":int(stop),"test_n":int(test.sum()),"horizons":[]}
        folds.append(fold)
        if min(fit.sum(),cal.sum(),val.sum(),test.sum())<100:
            fold["status"]="INSUFFICIENT_SPLITS"; continue
        x=np.array([r[3] for r in rows]); ret=np.array([r[4] for r in rows])
        for h in range(1,6):
            r=ret[:,h-1]; y=labels(r,cost+margin)
            if min(np.bincount(y[fit],minlength=3))<10 or min(np.bincount(y[cal],minlength=3))<10:
                continue
            prior=np.bincount(y[fit],minlength=3)/fit.sum()
            means=np.array([r[fit & (y==j)].mean() for j in range(3)])
            pv=[]; pt=[]
            for name,model in candidates()[0]:
                model.fit(x[fit],y[fit])
                calibrator=LogisticRegression(C=1,max_iter=500).fit(log_features(model.predict_proba(x[cal])),y[cal])
                pv.append(calibrator.predict_proba(log_features(model.predict_proba(x[val]))))
                pt.append(calibrator.predict_proba(log_features(model.predict_proba(x[test]))))
            pv=np.array(pv); pt=np.array(pt)
            weights=validation_weights(pv,y[val])
            vp=dict(zip(member_names,pv)); tp=dict(zip(member_names,pt))
            vp.update(mixtures(pv,weights)); tp.update(mixtures(pt,weights))
            vp["CONSENSUS"]=vp["WEIGHTED"]; tp["CONSENSUS"]=tp["WEIGHTED"]
            baseline_val=float(brier(np.tile(prior,(val.sum(),1)),y[val]).mean())
            base_test=brier(np.tile(prior,(test.sum(),1)),y[test])
            details={"horizon":h,"weights":dict(zip(member_names,weights.tolist())),"models":{}}
            fold["horizons"].append(details)
            for name in names:
                v,p=vp[name],tp[name]
                vb=float(brier(v,y[val]).mean())
                threshold=None; best=0.
                agreement=.75 if name=="CONSENSUS" else 0.
                if vb<baseline_val:
                    for q in (.40,.45,.50,.55,.60,.65,.70,.75,.80):
                        actions=nonoverlap(o[val],agreed_actions(v,pv,means,cost,q,agreement),h,900)
                        s=score(actions,r[val],cost)
                        if s["signals"]>=30 and s["mean_net_bps_per_origin"]>best:
                            best=s["mean_net_bps_per_origin"]; threshold=q
                actions=agreed_actions(p,pt,means,cost,threshold,agreement) if threshold is not None else np.zeros(test.sum(),dtype=int)
                actions=nonoverlap(o[test],actions,h,900)
                gap=brier(p,y[test])-base_test
                s=score(actions,r[test],cost)
                details["models"][name]={"threshold":threshold,"validation_brier":vb,"brier":float(brier(p,y[test]).mean()),
                    "baseline_brier":float(base_test.mean()),"policy":s}
                records[name][h].append((o[test],actions,r[test],gap,p,y[test],i))
    summary={name:[] for name in names}
    overlap={}
    for h in range(1,6):
        aligned={}
        for name in names:
            rec=records[name][h]
            if not rec: continue
            o,actions,r,gap,p,y=[np.concatenate([v[j] for v in rec]) for j in range(6)]
            actions=nonoverlap(o,actions,h,900)
            aligned[name]=actions
            s=score(actions,r,cost)
            net=actions*r-cost*(actions!=0)
            fold_net=[]; wins=0; pos=0
            offset=0
            for v in rec:
                length=len(v[0]); value=float(net[offset:offset+length].mean()); offset+=length
                fold_net.append(value); wins+=int(v[3].mean()<0)
            pos=sum(v>0 for v in fold_net); neg=sum(v<0 for v in fold_net)
            ci=interval(net,o,900); long_ci=ci["5"]["interval"]
            gate=len(rec)==5 and wins>=4 and pos>=4 and neg==0 and s["signals"]>=100 and long_ci is not None and long_ci[0]>0
            summary[name].append({"horizon":h,"folds":len(rec),"n":len(o),"brier":float(brier(p,y).mean()),
                "brier_gap":float(gap.mean()),"class_accuracy":float(np.mean(p.argmax(axis=1)==y)),
                "baseline_wins":wins,"positive_folds":pos,"negative_folds":neg,"policy":s,
                "net_interval_by_block_days":ci,"research_gate":"PASS_DESCRIPTIVE" if gate else "REJECT"})
        pairs=[]
        for i,name in enumerate(names):
            if name not in aligned: continue
            for other in names[i+1:]:
                if other not in aligned: continue
                a,b=aligned[name],aligned[other]
                union=int(np.sum((a!=0)|(b!=0))); both=int(np.sum((a!=0)&(b!=0)))
                pairs.append({"a":name,"b":other,"both_active":both,"same_direction":int(np.sum((a==b)&(a!=0))),
                    "opposite_direction":int(np.sum((a==-b)&(a!=0)&(b!=0))),"active_jaccard":both/union if union else None})
        overlap[str(h)]=pairs
    return {"status":"RESEARCH_ONLY","version":"ensemble-v1","experiment":experiment,"samples":matched,"primary_samples":n,
            "cost_bps":cost,"margin_bps":margin,"members":member_names,"folds":folds,"summary":summary,"signal_overlap":overlap,
            "note":"Enhanced features only; identical origins for all models. Equal and shrunk validation-weighted calibrated member probabilities; VOTE uses class vote frequencies (not calibrated). CONSENSUS requires 75% member class agreement. Thresholds selected on validation; test signals non-overlapping per horizon. Bootstrap intervals exploratory; repeated historical holdouts are not fresh forward evidence. No live promotion."}
