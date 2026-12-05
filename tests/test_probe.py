from backend.probe import compare
def test_offset_comparison():
    b=dict(timeframe="M15",server_time=100000,open=10,high=11,low=9,close=10)
    r=compare([b],{("M15",92800):b})
    assert r["120"]["M15"]["matched"]==1
    assert r["180"]["M15"]["overlap"]==0
