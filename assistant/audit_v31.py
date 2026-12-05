"""Audit features before training, excluding final holdout."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .data import load_candles
from .features import make_examples
from .research_v3 import TRAIN_END,HOLDOUT_START,EXTRA
from .session_v31 import features,session_segments

def run(csv):
    d=load_candles(csv)
    d=d.loc[d.time<HOLDOUT_START].reset_index(drop=True)
    base=make_examples(d)
    seg,bridge=session_segments(d)
    gaps=d.time.diff().gt(pd.Timedelta("15min"))
    report={"revision":"v3.1","holdout_start":str(HOLDOUT_START),"candidate_bridges":int(bridge.sum()),"unbridged_gaps":int((gaps & ~bridge).sum()),"longest_bridged_segment":int(seg.value_counts().max()),"policies":{}}
    for policy in ("strict","bridge"):
        f=features(d,policy)
        cols=list(dict.fromkeys(EXTRA+["hurst_32","hurst_64","hurst_256"]))
        cols=[c for c in cols if c in f]
        a=base[["time","target"]].merge(f[["time",*cols]],on="time",validate="one_to_one")
        a[cols]=a[cols].replace([np.inf,-np.inf],np.nan)
        train=a.loc[a.time+pd.Timedelta("1h")<TRAIN_END]
        val=a.loc[a.time>=TRAIN_END]
        report["policies"][policy]={"rows":{"train":len(train),"validation":len(val)},"availability_train":train[cols].notna().mean().to_dict(),"availability_validation":val[cols].notna().mean().to_dict()}
    report["limitations"]=["Candidate closures inferred from development data, not verified calendar.","Short-window Hurst is a noisy proxy.","No model fitting or holdout evaluation."]
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--csv",required=True)
    p.add_argument("--out",required=True)
    args=p.parse_args()
    report=run(args.csv)
    out=Path(args.out)
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("x") as f:
        json.dump(report,f,indent=2)
    print(json.dumps(report,indent=2))
