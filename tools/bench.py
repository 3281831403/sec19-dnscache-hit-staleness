"""Benchmark for the resolver cache lifetime table."""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import suffixttl as mod

QUALITY_MIN = 0.90
SIZE_MAX = 320

ZONES = ("example.com", "shop.net", "cdn.org", "api.io", "mail.co", "edge.dev",
         "static.app", "lab.internal", "cloud.zone", "mesh.link")


def build(scale):
    if scale == "small":
        seed, zones, samples, queries, low, high = 991, 3, 120, 80, 30, 150
    else:
        seed, zones, samples, queries, low, high = 992, 8, 300, 120, 40, 300
    rnd = random.Random(seed)
    ttls = {zone: rnd.randint(low, high) for zone in ZONES[:zones]}

    def name(zone):
        host = rnd.choice(("www", "api", "img", "assets", "edge", "cache", "node"))
        return "%s.%s" % (host, zone)

    def record(zone):
        age = rnd.randint(1, ttls[zone] + 60)
        return {"name": name(zone), "age": age, "serve": 1 if age <= ttls[zone] else 0}

    rows = []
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
        value = record(zone)
        asked.append({"name": value["name"], "age": value["age"]})
        truth.append(value["serve"])
    return rows, asked, truth


def quality_of(preds, truth):
    hits = sum(1 for pred, want in zip(preds, truth) if pred == want)
    return hits / float(len(truth)) if truth else 0.0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", choices=("small", "large", "both"), default="small")
    args = parser.parse_args()
    scales = ("small", "large") if args.scale == "both" else (args.scale,)
    for scale in scales:
        samples, queries, truth = build(scale)
        model = mod.fit(samples)
        data = mod.serialize(model)
        restored = mod.deserialize(data)
        preds = mod.score(restored, queries)
        quality = quality_of(preds, truth)
        status = "PASS" if quality >= QUALITY_MIN and len(data) <= SIZE_MAX else "FAIL"
        print("scale=%-5s samples=%-4d queries=%-3d quality=%.4f size=%d "
              "quality_min=%.2f size_max=%d -> %s"
              % (scale, len(samples), len(queries), quality, len(data),
                 QUALITY_MIN, SIZE_MAX, status))


if __name__ == "__main__":
    main()
