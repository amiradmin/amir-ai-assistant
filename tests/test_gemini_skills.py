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
    def fake(req,timeout):
        assert req.full_url=="https://api.groq.com/openai/v1/chat/completions"
        assert req.get_header("Authorization")=="Bearer test"
        assert json.loads(req.data)["model"]=="openai/gpt-oss-20b"
        return BytesIO(json.dumps({"choices":[{"finish_reason":"stop","message":{"content":json.dumps(data)}}]}).encode())
    monkeypatch.setattr(engine,"urlopen",fake)
    report=engine.analyze({"symbol":"XAUUSD_l"},provider="groq")
    assert report["provider"]=="groq" and report["analysis"]==data
