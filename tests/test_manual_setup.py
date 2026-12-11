import copy
import unittest

from assistant.manual_setup import Policy, advance, check_bars, new_setup, observe

START = 900 * 500
POLICY = Policy(extra_cost=0.01)
SPEC = {"tick_size": 0.01, "point": 0.01, "stops_level": 0}


def bar(index, close=99.5, high=100.0, low=99.0, opening=None):
    return {"time": START + index * 900, "open": close if opening is None else opening,
            "high": high, "low": low, "close": close, "source": "ea_utc"}


def mirror(candle):
    return dict(candle, open=200 - candle["open"], close=200 - candle["close"],
                high=200 - candle["low"], low=200 - candle["high"])


class ManualSetupTest(unittest.TestCase):
    def fixture(self, sell=False):
        self.bars = [bar(i) for i in range(-49, 1)]
        self.bars[-8]["low"] = 98.9
        self.hourly = [bar(i) for i in range(-49, 1)]
        self.hourly[8]["high"] = 110
        self.hourly[18]["high"] = 120
        self.sign = -1 if sell else 1
        if sell:
            self.bars = list(map(mirror, self.bars))
            self.hourly = list(map(mirror, self.hourly))
        self.now = START + 900
        self.setup = new_setup(self.now, {"M15": 35 * self.sign, "H1": 40 * self.sign, "H4": None},
                               self.bars, POLICY, self.now)

    def push(self, candle, price=100.55, issue=None):
        self.bars.append(mirror(candle) if self.sign == -1 else candle)
        self.now = candle["time"] + 900 + 5
        bid = price if self.sign == 1 else 200 - price
        self.quote = {"bid": bid, "ask": bid + 0.02, "quote_time": self.now}
        advance(self.setup, self.now, self.bars, self.hourly, self.quote, SPEC, POLICY, issue)
        return self.setup["status"]

    def breakout_and_retest(self):
        self.assertEqual(self.push(bar(1, 100.25, 100.4, 99.9)), "WAIT_FOR_RETEST")
        self.assertEqual(self.push(bar(2, 100.12, 100.4, 99.98)), "WAIT_FOR_CONFIRMATION")

    def test_buy_and_sell_use_three_distinct_candles_and_lock_level(self):
        for sell in (False, True):
            with self.subTest(sell=sell):
                self.fixture(sell)
                initial_level = self.setup["breakout"]
                self.breakout_and_retest()
                self.assertEqual(self.push(bar(3, 100.55, 100.6, 100.1, 100.15)), "ENTRY_CONFIRMED")
                self.assertEqual(self.setup["breakout"], initial_level)
                self.assertEqual([x["candle"] for x in self.setup["events"]],
                                 [START + i * 900 for i in (1, 2, 3)])
                self.assertGreaterEqual(self.setup["levels"]["reward_risk"], 1.5)
                self.assertEqual(self.setup["levels"]["tp1"], 90 if sell else 110)
                self.assertEqual(self.setup["levels"]["tp2"], 80 if sell else 120)
                advance(self.setup, self.now, self.bars, self.hourly, self.quote, SPEC, POLICY)
                self.assertEqual(len(self.setup["events"]), 3)

    def test_missed_entry_on_quote_runaway(self):
        self.fixture()
        self.breakout_and_retest()
        self.assertEqual(self.push(bar(3, 100.55, 100.6, 100.1, 100.15), price=101.2), "ENTRY_MISSED")
        self.assertFalse(self.setup.get("confirmed_at"))

    def test_broken_structure_and_missing_target_invalidate(self):
        self.fixture()
        self.breakout_and_retest()
        self.assertEqual(self.push(bar(3, 99.6, 100.1, 99.5)), "SETUP_INVALIDATED")
        self.fixture()
        self.breakout_and_retest()
        self.hourly[18]["high"] = 100
        self.assertEqual(self.push(bar(3, 100.55, 100.6, 100.1, 100.15)), "SETUP_INVALIDATED")
        self.assertIn("Two usable", self.setup["reason"])

    def test_data_gap_and_expiry_prevent_confirmation(self):
        self.fixture()
        self.breakout_and_retest()
        self.assertEqual(self.push(bar(3, 100.55, 100.6, 100.1, 100.15), issue="Stale"),
                         "WAIT_FOR_CONFIRMATION")
        self.assertEqual(self.push(bar(4, 100.55, 100.6, 100.1, 100.15)), "SETUP_INVALIDATED")
        self.fixture()
        self.breakout_and_retest()
        self.setup["expires_at"] = self.now + 1
        self.assertEqual(self.push(bar(3, 100.55, 100.6, 100.1, 100.15)), "SETUP_EXPIRED")
        self.assertEqual(self.push(bar(4, 100.55, 100.6, 100.1, 100.15)), "SETUP_EXPIRED")
        self.assertEqual(sum(event["status"] == "SETUP_EXPIRED" for event in self.setup["events"]), 1)

    def test_bar_quality_rejects_stale_unclosed_gapped_and_unverified(self):
        self.fixture()
        strict = lambda *args: False
        self.assertIsNone(check_bars(self.bars, 900, self.now, strict))
        self.assertIn("stale", check_bars(self.bars, 900, self.now + 1800, strict))
        self.assertIn("unclosed", check_bars(self.bars, 900, self.now - 1, strict))
        gapped = [bar(-50), *self.bars[1:]]
        self.assertIn("gap", check_bars(gapped, 900, self.now, strict).lower())
        corrupted = copy.deepcopy(self.bars)
        corrupted[-5]["source"] = "legacy_unverified"
        self.assertIn("provenance", check_bars(corrupted, 900, self.now, strict))

    def test_hypothetical_observation_uses_later_exit_side(self):
        self.fixture(sell=True)
        self.breakout_and_retest()
        self.push(bar(3, 100.55, 100.6, 100.1, 100.15))
        observe(self.setup, {"bid": 79, "ask": 79.5, "quote_time": self.now}, self.now)
        self.assertEqual(self.setup["outcome"]["status"], "OBSERVING")
        observe(self.setup, {"bid": 79, "ask": 80.5, "quote_time": self.now + 1}, self.now + 1)
        self.assertEqual(self.setup["outcome"]["status"], "OBSERVING")
        self.assertEqual(self.setup["outcome"]["tp1_at"], self.now + 1)
        observe(self.setup, {"bid": 79, "ask": 79.5, "quote_time": self.now + 2}, self.now + 2)
        self.assertEqual(self.setup["outcome"]["status"], "TP2_OBSERVED")


if __name__ == "__main__":
    unittest.main()


def test_easy_trade_structure_rejects_missing_or_stale_candles():
    from assistant.manual_setup import easy_trade_stops
    assert easy_trade_stops([], {}, {}, 1800, lambda *args: False)["stops"] == {}
    bars = [{"time": i*900, "open": 100, "high": 102, "low": 98, "close": 100,
             "source": "ea_utc"} for i in range(50)]
    assert easy_trade_stops(bars, {}, {}, 51*900, lambda *args: False)["stops"] == {}


def test_easy_trade_structure_uses_independent_confirmed_swings():
    from assistant.manual_setup import easy_trade_stops
    bars = [{"time": i*900, "open": 100, "high": 102, "low": 98, "close": 100,
             "source": "ea_utc"} for i in range(50)]
    bars[43]["low"] = 95
    bars[44]["high"] = 105
    quote = {"bid": 100, "ask": 100.1}
    spec = {"tick_size": 0.01, "point": 0.01, "stops_level": 0}
    result = easy_trade_stops(bars, quote, spec, 50*900, lambda *args: False)
    assert result["stops"]["BUY"] < 95
    assert result["stops"]["SELL"] > 105.1
    bars[49]["low"] = 94
    assert "BUY" not in easy_trade_stops(bars, quote, spec, 50*900, lambda *args: False)["stops"]
