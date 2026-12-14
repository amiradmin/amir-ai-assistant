"""Research-only regime specialists and validation-selected fallback policy."""
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_learning import eligible_windows, extract_features
from assistant.kalman_regime import classify, REGIMES, VERSION

MIN_TRAIN=150
MIN_VALIDATION=50
MIN_TEST=50
ALPHAS=(100,1000,10000)

def evaluate(bars,step):
    data=[]
    short=step==900
    for history,future in eligible_windows(bars,step,adaptive=short,short_m15=short):
        state=classify(history,step)
        if state["regime"] not in REGIMES:
            continue
        x=extract_features(history,step,adaptive=short,short_m15=short)
        if x is None or not np.isfinite(x).all():
            continue
        data.append((state["origin"],future[-1]["time"]+step,state["regime"],x,history[-1]["close"],[b["close"] for b in future]))
    n=len(data)
    if n<500:
        return {"status":"INSUFFICIENT_DATA","samples":n}
    origin=np.array([r[0] for r in data]); target=np.array([r[1] for r in data])
    labels=np.array([r[2] for r in data]); x=np.array([r[3] for r in data])
    ref=np.array([r[4] for r in data]); actual=np.array([r[5] for r in data])
    y=10000*np.log(actual/ref[:,None])
    c1,c2=origin[int(n*.6)],origin[int(n*.8)]
    train=(origin<c1)&(target<=c1)
    val=(origin>=c1)&(origin<c2)&(target<=c2)
    test=origin>=c2
    fit=(origin<c2)&(target<=c2)
    if min(train.sum(),val.sum(),test.sum())<50:
        return {"status":"INSUFFICIENT_SPLITS","samples":n}
    def model(mask,alpha):
        return make_pipeline(StandardScaler(),Ridge(alpha=alpha)).fit(x[mask],y[mask])
    def predict(m,mask):
        return ref[mask,None]*np.exp(np.clip(m.predict(x[mask]),-1000,1000)/10000)
    def loss(p,mask):
        return np.mean(np.abs(np.log(p/actual[mask])),axis=0)
    def choose_alpha(tr,va):
        return min((float(np.mean(loss(predict(model(tr,a),va),va))),a) for a in ALPHAS)[1]
    alpha=choose_alpha(train,val)
    global_initial=model(train,alpha)
    global_final=model(fit,alpha)
    global_test=predict(global_final,test)
    policy_test=ref[test,None]*np.ones((1,5))
    groups=[]
    for regime in REGIMES:
        group=labels==regime
        tr,va,te,fi=train&group,val&group,test&group,fit&group
        nt,nv,ne=int(tr.sum()),int(va.sum()),int(te.sum())
        specialist_alpha=None
        specialist_initial=None
        specialist_final=None
        if nt>=MIN_TRAIN and nv>=MIN_VALIDATION:
            specialist_alpha=choose_alpha(tr,va)
            specialist_initial=model(tr,specialist_alpha)
            specialist_final=model(fi,specialist_alpha)
        choices=["BASELINE"]*5
        validation=None
        if nv>=MIN_VALIDATION:
            baseline=loss(np.broadcast_to(ref[va,None],actual[va].shape),va)
            global_loss=loss(predict(global_initial,va),va)
            specialist_loss=loss(predict(specialist_initial,va),va) if specialist_initial is not None else None
            validation={"baseline":baseline.tolist(),"global":global_loss.tolist(),"specialist":specialist_loss.tolist() if specialist_loss is not None else None}
            for h in range(5):
                # Require at least 1% improvement over baseline before using a model.
                candidates=[(float(baseline[h]),"BASELINE")]
                if global_loss[h]<.99*baseline[h]:
                    candidates.append((float(global_loss[h]),"GLOBAL"))
                if specialist_loss is not None and specialist_loss[h]<.99*baseline[h] and specialist_loss[h]<.99*global_loss[h]:
                    candidates.append((float(specialist_loss[h]),"SPECIALIST"))
                choices[h]=min(candidates)[1]
        stats=[]
        if ne:
            g=predict(global_final,te)
            s=predict(specialist_final,te) if specialist_final is not None else None
            r=ref[te]; truth=actual[te]
            p=np.broadcast_to(r[:,None],truth.shape).copy()
            for h,choice in enumerate(choices):
                if choice=="GLOBAL": p[:,h]=g[:,h]
                elif choice=="SPECIALIST": p[:,h]=s[:,h]
            policy_test[labels[test]==regime]=p
            for h in range(5):
                def metric(pred):
                    return {"mae":float(np.mean(abs(pred-truth[:,h]))),
                            "accuracy":float(100*np.mean(np.sign(pred-r)==np.sign(truth[:,h]-r)))}
                stats.append({"horizon":h+1,"selected":choices[h],"global":metric(g[:,h]),
                              "specialist":metric(s[:,h]) if s is not None else None,
                              "policy":metric(p[:,h]),"baseline_mae":float(np.mean(abs(r-truth[:,h])))})
        groups.append({"regime":regime,"train_n":nt,"validation_n":nv,"test_n":ne,"specialist_alpha":specialist_alpha,
                       "sufficient_test":ne>=MIN_TEST,"selected":choices,"validation_log_mae":validation,"stats":stats})
    aggregate=[]
    for h in range(5):
        a=actual[test,h]; r=ref[test]; p=policy_test[:,h]; g=global_test[:,h]
        aggregate.append({"horizon":h+1,"n":int(test.sum()),"policy_mae":float(np.mean(abs(p-a))),
                          "global_mae":float(np.mean(abs(g-a))),"baseline_mae":float(np.mean(abs(r-a))),
                          "policy_accuracy":float(100*np.mean(np.sign(p-r)==np.sign(a-r))),
                          "global_accuracy":float(100*np.mean(np.sign(g-r)==np.sign(a-r)))})
    return {"status":"RESEARCH_ONLY","version":"regime-ridge-v1","classifier":VERSION,"samples":n,
            "train_n":int(train.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum()),
            "holdout_start":int(c2),"global_alpha":alpha,"minimum_train":MIN_TRAIN,
            "minimum_validation":MIN_VALIDATION,"minimum_test":MIN_TEST,"groups":groups,"aggregate":aggregate,
            "note":"Validation-only per-horizon policy; baseline means unchanged price, not a directional signal. No live model promotion."}
