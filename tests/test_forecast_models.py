from assistant.forecast_models import features, training_examples, ensemble_weights, AI

def bars(n):
    return [(i*900,100,101,99,100,10) for i in range(n)]

def test_no_future_labels_and_nonoverlap():
    x,y,ends=training_examples(bars(200),3600,100*900)
    assert x and len(x)==len(y)==len(ends)
    assert max(ends)<=100*900
    assert all(b-a>=3600 for a,b in zip(ends,ends[1:]))

def test_gaps_rejected():
    b=bars(40)
    assert features(b)
    assert features(b[:20]+b[21:]) is None

def test_weights_require_shared_history():
    rows=[dict(gemini=1,groq=2,cloudflare=4)]*30
    assert ensemble_weights(rows[:29],AI)==dict.fromkeys(AI,1/3)
    w=ensemble_weights(rows,AI)
    assert abs(sum(w.values())-1)<1e-9
    assert w["gemini"]>w["groq"]>w["cloudflare"]


def test_neural_sequence_uses_only_past_bars():
    from assistant.forecast_cache import sequence
    b=bars(40)
    seq=sequence(b)
    assert len(seq)==32 and all(len(row)==5 for row in seq)
    x,y,ends=training_examples(bars(200),3600,100*900,sequence)
    assert x and max(ends)<=100*900
    assert all(len(sample)==32 for sample in x)
