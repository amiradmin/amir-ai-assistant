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
