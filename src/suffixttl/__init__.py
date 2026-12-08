"""Resolver cache lifetime table.

The public workload is a stream of ``(name, age, serve)`` records: a record is
``serve=1`` when the resolver answered it from cache and ``serve=0`` when the
entry was stale and had to be re-resolved.  Lifetimes are shared per suffix,
while ages accumulate per name, so the task is to recover one threshold per
suffix from many differently-aged names.

The previous implementation averaged the ages of served-by-cache records.  That
average is biased low (a uniform age distribution below the lifetime has mean
roughly half the lifetime), and the per-zone age tallies it stored made the
snapshot far too large.  Here we simply bracket the lifetime: the largest age
still answered from cache and the smallest age that was not are adjacent
observations around the true lifetime, so their midpoint recovers it.  The
snapshot stores only the suffix -> lifetime map, in a compact text encoding.
"""

MAGIC = b"ST3"
DEFAULT_TTL = 60


def _suffix(name):
    labels = str(name).split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else str(name)


def fit(samples):
    """Recover one lifetime per suffix from the serve/stale verdicts."""
    served = {}
    stale = {}
    for item in samples:
        suffix = _suffix(item["name"])
        age = int(item["age"])
        bucket = served if int(item["serve"]) else stale
        ages = bucket.setdefault(suffix, [])
        ages.append(age)

    table = []
    for suffix in sorted(set(served) | set(stale)):
        newest_served = max(served[suffix]) if suffix in served else None
        oldest_stale = min(stale[suffix]) if suffix in stale else None
        if newest_served is not None and oldest_stale is not None:
            ttl = (newest_served + oldest_stale - 1) // 2
        elif newest_served is not None:
            ttl = newest_served
        elif oldest_stale is not None:
            ttl = oldest_stale - 1
        else:  # pragma: no cover - the suffix came from one of the buckets
            ttl = DEFAULT_TTL
        table.append({"suffix": suffix, "ttl": max(0, int(ttl))})
    return {"table": table}


def score(model, queries):
    ttl = {row["suffix"]: int(row["ttl"]) for row in model.get("table", [])}
    default = int(model.get("default", DEFAULT_TTL))
    return [1 if int(query["age"]) <= ttl.get(_suffix(query["name"]), default) else 0
            for query in queries]


# Separators that cannot occur inside a DNS label.  Storing names and lifetimes
# as two separator-joined runs keeps the snapshot roughly the size of the
# suffix strings themselves, well under the byte budget.
_NAME_SEP = ","
_RUN_SEP = b"|"


def serialize(model):
    rows = model.get("table", [])
    names = _NAME_SEP.join(row["suffix"] for row in rows)
    ttls = _NAME_SEP.join(str(int(row["ttl"])) for row in rows)
    return MAGIC + names.encode("utf-8") + _RUN_SEP + ttls.encode("utf-8")


def deserialize(data):
    if data[:len(MAGIC)] == MAGIC:
        payload = data[len(MAGIC):]
    else:
        payload = data
    names_part, _, ttls_part = payload.partition(_RUN_SEP)
    names = names_part.decode("utf-8").split(_NAME_SEP) if names_part else []
    ttls = ttls_part.decode("utf-8").split(_NAME_SEP) if ttls_part else []
    table = [{"suffix": name, "ttl": int(ttl)} for name, ttl in zip(names, ttls)]
    return {"table": table}
