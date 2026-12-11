from assistant.gemini.forecast import validate_forecasts, recent_features

def test_forecast_requires_verified_frame_and_bounded_prices():
    evidence={"forecast_context":{"origin":900,"reference_close":100},
              "technical":{"M15":{"status":"AVAILABLE","stale":False,"atr14":2}}}
    result=validate_forecasts({"M15":{"low":98,"close":101,"high":104},"H4":{"low":98,"close":101,"high":104}},evidence)
    assert result["M15"]["target"]==1800
    assert "H4" not in result
    assert not validate_forecasts({"M15":{"low":98,"close":101,"high":999}},evidence)
    assert not validate_forecasts({"M15":{"low":102,"close":101,"high":104}},evidence)

def test_recent_features_excludes_future_candles():
    bars=[dict(time=i*60,open=100,high=101,low=99,close=100,volume=10,spread=1,source="ea_utc") for i in range(40)]
    assert recent_features(bars,60,1800)["as_of"]==1800
    assert recent_features(bars,60,1800)["candles"][-1][0]==1740
