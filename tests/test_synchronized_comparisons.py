from backend.gauge_performance import synchronized_comparisons


def point(at, prediction, actual=100):
    return {"target_at": at, "created_at": at, "predicted_close": prediction, "actual_close": actual}


def test_intersection_and_equal_sample_mae():
    series = {"gemini": [point("a", 101), point("b", 102), point("c", 99)],
              "groq": [point("b", 103), point("c", 100), point("d", 102)],
              "cloudflare": [point("b", 101), point("c", 98)]}
    result = synchronized_comparisons(series)
    assert [p["target_at"] for p in result["series"]] == ["b", "c"]
    assert result["samples"] == 2
    assert result["mae"] == {"gemini": 1.5, "groq": 1.5, "cloudflare": 1.5}


def test_conflicting_real_prices_are_excluded():
    result = synchronized_comparisons({"gemini": [point("a", 100)], "groq": [point("a", 100)],
                                       "cloudflare": [point("a", 100, 101)]})
    assert result["samples"] == 0
    assert all(v is None for v in result["mae"].values())


def test_missing_provider_and_limit():
    points = [point(str(i).zfill(3), 101) for i in range(50)]
    assert synchronized_comparisons({"gemini": points})["samples"] == 0
    result = synchronized_comparisons({k: points for k in ("gemini", "groq", "cloudflare")})
    assert result["samples"] == 40
    assert result["series"][0]["target_at"] == "010"
