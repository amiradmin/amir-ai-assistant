from assistant.decision import evaluate

def test_missing_data_fails_closed():
    r=evaluate({},None,100000)
    assert r["decision"]=="WAIT" and r["candidate"] is None
    assert not r["execution_enabled"] and not r["validated"]

def test_stale_and_unverified_bars_block():
    bars=[dict(time=i*300,open=100,high=101,low=99,close=100,source="historical_csv") for i in range(60)]
    r=evaluate({"M5":bars},None,18000)
    assert not next(c for c in r["checks"] if c["name"]=="M5 closed candles")["passed"]
    assert r["candidate"] is None

def test_fresh_bars_do_not_authorize_trading():
    now=360000
    frames={tf:[dict(time=now-(60-i)*step,open=100,high=101,low=99,close=100,source="ea_utc") for i in range(60)] for tf,step in (("H1",3600),("M15",900),("M5",300))}
    a=dict(connected=True,symbol="XAUUSD_l",received_at=now,quote_time=now,bid=100,ask=100.1)
    r=evaluate(frames,a,now)
    assert all(c["passed"] for c in r["checks"][:4])
    assert r["decision"]=="WAIT" and r["candidate"] is None
