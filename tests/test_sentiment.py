import pytest
from assistant.sentiment import validate
def test_scores():
    items=[{"id":1},{"id":2}]
    d={"ratings":[{"id":1,"score":80},{"id":2,"score":-20}],"summary":"test","drivers":[],"risks":[],"central_bank":"unknown"}
    r=validate(d,items,"test")
    assert r["score"]==30 and r["counts"]=={"bullish":1,"bearish":1,"neutral":0}
    d["ratings"][1]["id"]=1
    with pytest.raises(ValueError):validate(d,items,"test")


def test_provider_timeout_parameter(monkeypatch):
    import assistant.sentiment as module
    from urllib.error import HTTPError
    monkeypatch.setenv("GROQ_API_KEY","test")
    def fail(request, timeout):
        assert timeout==10
        raise HTTPError(request.full_url,503,"unavailable",{},None)
    monkeypatch.setattr(module,"urlopen",fail)
    with pytest.raises(HTTPError): module.analyze_groq([{"id":1,"title":"test"}],timeout=10)


def test_openrouter_free_only(monkeypatch):
    import pytest
    from assistant.openrouter_client import complete
    monkeypatch.setenv("OPENROUTER_MODEL","paid/model")
    with pytest.raises(ValueError):complete("test")


def test_openrouter_decode_response():
    from assistant.openrouter_client import decode_response,ResponseError
    def envelope(content,finish="stop"):
        return {"model":"example/free:free","choices":[{"finish_reason":finish,"message":{"content":content}}]}
    assert decode_response(envelope('{"score":0}'))[0]=={"score":0}
    assert decode_response(envelope('```json\n{"score":0}\n```'))[0]=={"score":0}
    for response,code in [(envelope("{}", "length"),"OUTPUT_TOKEN_LIMIT"),(envelope("not json"),"INVALID_JSON"),(envelope("[]"),"INVALID_JSON_OBJECT"),(envelope(None),"EMPTY_RESPONSE"),({},"MISSING_CHOICES")]:
        with pytest.raises(ResponseError,match=code):decode_response(response)


def test_openrouter_retries_incomplete_ratings_once(monkeypatch):
    from assistant import openrouter_client
    from assistant.sentiment import analyze_openrouter
    calls=[]
    def fake(prompt,**kwargs):
        calls.append(prompt)
        return ({"ratings":[] if len(calls)==1 else [{"id":1,"score":15}],"summary":"Mixed","drivers":[],"risks":[],"central_bank":"unknown"},"example:free")
    monkeypatch.setattr(openrouter_client,"complete",fake)
    result=analyze_openrouter([{"id":1,"title":"Gold market"}])
    assert result["score"]==15 and len(calls)==2


def test_openrouter_does_not_store_invalid_ratings(monkeypatch):
    from assistant import openrouter_client
    from assistant.openrouter_client import ResponseError
    from assistant.sentiment import analyze_openrouter
    calls=[]
    def fake(prompt,**kwargs):
        calls.append(prompt)
        return ({"ratings":[],"summary":"Mixed","drivers":[],"risks":[],"central_bank":"unknown"},"example:free")
    monkeypatch.setattr(openrouter_client,"complete",fake)
    with pytest.raises(ResponseError,match="INVALID_HEADLINE_SCHEMA"):
        analyze_openrouter([{"id":1,"title":"Gold market"}])
    assert len(calls)==2
