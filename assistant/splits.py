"""Chronological research splits; no random leakage of time labels."""
from __future__ import annotations

import pandas as pd


def chronological_split(examples: pd.DataFrame, *, horizon: int = 4):
    if len(examples) < 400:
        raise ValueError("Require at least 400 uninterrupted feature/target examples")
    n = len(examples)
    train_end, val_end = int(n * .6), int(n * .8)
    train = examples.iloc[:max(0, train_end - horizon)].copy()
    val = examples.iloc[train_end:max(train_end, val_end - horizon)].copy()
    test = examples.iloc[val_end:].copy()
    if min(map(len, (train, val, test))) < 50:
        raise ValueError("Chronological splits too small")
    if any(len(set(g["target"])) < 2 for g in (train, val, test)):
        raise ValueError("Need at least two target classes in each time split")
    return train, val, test
