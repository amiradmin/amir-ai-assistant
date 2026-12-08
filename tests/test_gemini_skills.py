from assistant.gemini.engine import indicators
from datetime import datetime,timezone
def test_gap():
    bars=[dict(time=900*i,open=10,high=11,low=9,close=10,source="historical_csv") for i in range(60)]
    now=datetime.fromtimestamp(60*900,timezone.utc)
    assert indicators(bars,15,now)["rsi14"]==50
    assert indicators(bars[:30]+bars[31:],15,now)["status"]=="INSUFFICIENT_OR_UNCLOSED"


def test_groq_report(monkeypatch):
    import json
    from io import BytesIO
    from assistant.gemini import engine
    monkeypatch.setenv("GROQ_API_KEY","test")
    monkeypatch.setenv("GROQ_SENTIMENT_MODEL","openai/gpt-oss-20b")
    data={key:"Research only" for key in engine.SKILLS}
    data["timeframes"]={tf:{"score":30,"reason":"Example"} for tf in engine.TIMEFRAMES}
    def fake(req,timeout):
        assert req.full_url=="https://api.groq.com/openai/v1/chat/completions"
        assert req.get_header("Authorization")=="Bearer test"
        assert json.loads(req.data)["model"]=="openai/gpt-oss-20b"
        return BytesIO(json.dumps({"choices":[{"finish_reason":"stop","message":{"content":json.dumps(data)}}]}).encode())
    monkeypatch.setattr(engine,"urlopen",fake)
    report=engine.analyze({"symbol":"XAUUSD_l"},provider="groq")
    assert report["provider"]=="groq" and report["analysis"]=={k:data[k] for k in engine.SKILLS}
    assert all(v["score"] is None for v in report["timeframes"].values())


def test_timeframe_validation():
    import pytest
    from assistant.gemini.engine import validate_timeframes,TIMEFRAMES
    values={tf:{"score":25,"reason":"Historical alignment"} for tf in TIMEFRAMES}
    frame=dict(status="AVAILABLE",as_of="2026-12-07T10:00:00+00:00",stale=False,close=10,ema10=10,ema20=9,ema50=8,rsi14=55,adx14=20,macd_histogram=1)
    result=validate_timeframes(values,{"technical":{"M15":frame}})
    assert result["M15"]["score"]==25
    assert result["H1"]["score"] is None
    assert result["H1"]["reason"]=="No stored closed candles for this timeframe."
    values["H4"]["score"]=101
    with pytest.raises(ValueError):validate_timeframes(values,{})


def test_openrouter_report(monkeypatch):
    from assistant.gemini import engine
    from assistant import openrouter_client
    data={key:"Research only" for key in engine.SKILLS}
    data["timeframes"]={tf:{"score":None,"reason":"No data"} for tf in engine.TIMEFRAMES}
    monkeypatch.setattr(openrouter_client,"complete",lambda *a,**k:(data,"example/free-model"))
    report=engine.analyze({"symbol":"XAUUSD_l"},provider="openrouter")
    assert report["provider"]=="openrouter" and report["model"]=="example/free-model"
