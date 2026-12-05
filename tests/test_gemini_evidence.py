from datetime import datetime,timezone
from assistant.gemini.evidence import technical_evidence,fundamental_evidence

def test_gap_preserved():
    bars=[dict(time=i*3600,open=10,high=11,low=9,close=10,source="historical_csv") for i in range(60) if i!=40]
    now=datetime.fromtimestamp(60*3600,timezone.utc)
    result=technical_evidence(bars,60,now)
    assert result["contiguous_bars"]==19
    assert result["status"]=="INSUFFICIENT_OR_UNCLOSED"
    assert result["provisional"]["status"]=="PROVISIONAL_GAPS_UNVERIFIED"
    assert result["provisional"]["observed_bars"]==59
    assert result["gap_counts_seconds"]=={"7200":1}

def test_news():
    now=datetime.now(timezone.utc)
    headlines=[dict(title=t,published=now.isoformat(),score=s) for t,s in [("Gold rises - A",30),("Gold rises - B",30),("Gold retail rates - C",-30)]]
    result=fundamental_evidence({"headlines":headlines},now,now)
    assert result["score"]==30
    assert result["duplicates_removed"]==1
    assert result["retail_excluded"]==1
