from assistant.gemini.engine import indicators
from datetime import datetime,timezone
def test_gap():
    bars=[dict(time=900*i,open=10,high=11,low=9,close=10,source="historical_csv") for i in range(60)]
    now=datetime.fromtimestamp(60*900,timezone.utc)
    assert indicators(bars,15,now)["rsi14"]==50
    assert indicators(bars[:30]+bars[31:],15,now)["status"]=="INSUFFICIENT_OR_UNCLOSED"
