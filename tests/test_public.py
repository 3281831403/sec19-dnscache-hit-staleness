"""Resolver cache lifetimes: serve verdicts against table bytes.

Every case builds the model, serializes it, restores it from those bytes and
only then scores the queries, so both objectives are measured on the shipped
snapshot and never on in-process state.
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import suffixttl as mod

QUALITY_MIN = 0.9
SIZE_MAX = 320


ZONES = ("example.com", "shop.net", "cdn.org", "api.io", "mail.co", "edge.dev",
         "static.app", "corp.internal")


def make_workload(seed=1, zones=4, samples=200, queries=100, ttl_low=30,
                  ttl_high=300, empty=False):
    rnd = random.Random(seed)
    ttls = {zone: rnd.randint(ttl_low, ttl_high) for zone in ZONES[:zones]}

    def name(zone):
        host = rnd.choice(("www", "api", "img", "assets", "edge", "cache", "node",
                           "proxy", "static", "media"))
        return "%s.%s" % (host, zone)

    def record(zone):
        age = rnd.randint(1, ttls[zone] + 60)
        return {"name": name(zone), "age": age, "serve": 1 if age <= ttls[zone] else 0}

    rows = []
    if not empty:
        for zone in sorted(ttls):
            rows.append({"name": "probe." + zone, "age": ttls[zone], "serve": 1})
            rows.append({"name": "probe." + zone, "age": ttls[zone] + 1, "serve": 0})
        for _ in range(samples):
            rows.append(record(rnd.choice(sorted(ttls))))
        rnd.shuffle(rows)
    asked = []
    truth = []
    for _ in range(queries):
        zone = rnd.choice(sorted(ttls))
        record_value = record(zone)
        asked.append({"name": record_value["name"], "age": record_value["age"]})
        truth.append(record_value["serve"])
    return {"samples": rows, "queries": asked, "truth": truth}


def quality_of(preds, truth):
    hits = sum(1 for pred, want in zip(preds, truth) if pred == want)
    return hits / float(len(truth)) if truth else 0.0


CASES = [
    dict(seed=2401, zones=4),
    dict(seed=2402, zones=8, ttl_low=20, ttl_high=120),
    dict(seed=2403, zones=3, ttl_low=150, ttl_high=420, samples=160),
    dict(seed=2404, zones=6, samples=80),
    dict(seed=2405, zones=5, samples=240, ttl_low=40, ttl_high=280),
]


def check_preds(preds, workload):
    for pred in preds:
        assert pred in (0, 1)


def measure(**options):
    workload = make_workload(**options)
    model = mod.fit(workload["samples"])
    data = mod.serialize(model)
    restored = mod.deserialize(data)
    preds = mod.score(restored, workload["queries"])
    assert len(preds) == len(workload["queries"]), "score must answer every query"
    check_preds(preds, workload)
    return quality_of(preds, workload["truth"]), len(data)


def assert_balanced(**options):
    quality, size = measure(**options)
    assert quality >= QUALITY_MIN, "quality %.4f below %.4f" % (quality, QUALITY_MIN)
    assert size <= SIZE_MAX, "size %d above %d" % (size, SIZE_MAX)


def accepted(quality, size):
    return quality >= QUALITY_MIN and size <= SIZE_MAX


def test_baseline_lifetimes():
    assert_balanced(**CASES[0])


def test_many_zones():
    assert_balanced(**CASES[1])


def test_long_lifetimes():
    assert_balanced(**CASES[2])


def test_small_log():
    assert_balanced(**CASES[3])


def test_roundtrip_is_deterministic():
    workload = make_workload(**CASES[4])
    model = mod.fit(workload["samples"])
    data = mod.serialize(model)
    assert data == mod.serialize(mod.fit(workload["samples"]))
    restored = mod.deserialize(data)
    assert mod.score(restored, workload["queries"]) == mod.score(model, workload["queries"])
    quality = quality_of(mod.score(restored, workload["queries"]), workload["truth"])
    assert quality >= QUALITY_MIN
    assert len(data) <= SIZE_MAX
