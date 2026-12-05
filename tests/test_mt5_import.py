import pandas as pd
from assistant.mt5_import import read_m1, aggregate

def test_native_import_and_gap(tmp_path):
    p=tmp_path/"native.csv"
    t=pd.date_range("2024-01-01",periods=30,freq="min").delete(17)
    d=pd.DataFrame({"<DATE>":t.strftime("%Y.%m.%d"),"<TIME>":t.strftime("%H:%M:%S"),"<OPEN>":10,"<HIGH>":12,"<LOW>":9,"<CLOSE>":11,"<TICKVOL>":3,"<VOL>":0,"<SPREAD>":2})
    d.to_csv(p,sep="\t",index=False)
    m=read_m1(p,"+02:00")
    a=aggregate(m,15)
    assert len(a)==1
    assert a.tick_volume.iloc[0]==45
    assert str(a.time.iloc[0])=="2023-12-31 22:00:00+00:00"
