"""Resolver cache lifetime table (initial implementation).

For every suffix the trainer collects the ages that were still answered from
cache and stores the mean age as the suffix lifetime, next to the full age
tally so the zone profile can be reviewed.  A mean is a compact summary that is
not thrown off by a handful of very old replies.
"""

import json

MAGIC = b"ST2"
DEFAULT_TTL = 60


def _suffix(name):
    labels = str(name).split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else str(name)


def fit(samples):
    ages = {}
    for item in samples:
        if int(item["serve"]):
            tally = ages.setdefault(_suffix(item["name"]), {})
            age = int(item["age"])
            tally[age] = tally.get(age, 0) + 1
    table = []
    for suffix in sorted(ages):
        tally = ages[suffix]
        total = sum(age * seen for age, seen in tally.items())
        count = sum(tally.values())
        table.append({"suffix": suffix, "ttl": total // count, "ages": tally,
                      "samples": count, "lowest": min(tally), "highest": max(tally),
                      "review": "zone-profile"})
    return {"table": table}


def score(model, queries):
    ttl = {row["suffix"]: int(row["ttl"]) for row in model.get("table", [])}
    return [1 if int(query["age"]) <= ttl.get(_suffix(query["name"]), DEFAULT_TTL) else 0
            for query in queries]


def serialize(model):
    return MAGIC + json.dumps(model, sort_keys=True).encode("utf-8")


def deserialize(data):
    return json.loads(data[3:].decode("utf-8"))
