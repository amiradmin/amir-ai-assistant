import pytest
from assistant.sentiment import validate
def test_scores():
    items=[{"id":1},{"id":2}]
    d={"ratings":[{"id":1,"score":80},{"id":2,"score":-20}],"summary":"test","drivers":[],"risks":[],"central_bank":"unknown"}
    r=validate(d,items,"test")
    assert r["score"]==30 and r["counts"]=={"bullish":1,"bearish":1,"neutral":0}
    d["ratings"][1]["id"]=1
    with pytest.raises(ValueError):validate(d,items,"test")
