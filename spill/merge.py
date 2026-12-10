"""Claims -> film page. Pure code, no LLM: trust and arithmetic must be repeatable and auditable.

Rules
- Facts (runtime, dates, cast...): best tier wins; ties go to the most recent; every other value is kept as a conflict.
- Numbers: grouped by metric/market/period/role/basis/blocked-seats. One point per origin (its latest).
  Re-reports of the same origin by different outlets count once. Points older than STALE_DAYS behind
  the newest point in the group are dropped (21 days for forecasts, 7 for tracked/claimed). SPILL figure = trust-weighted median of the points.
- Claim gap: 'claimed' (studio) vs 'tracked' (independent) for the same metric/market/period/basis.
"""
import datetime as dt
import re
from collections import defaultdict

from . import registry

STALE_DAYS = {"projection": 21, "tracked": 7, "claimed": 7}
TIER_WEIGHT = {1: 5, 2: 4, 3: 3, 4: 1, 5: 1}
LABEL_RANK = {"confirmed": 0, "reported": 1, "rumour": 2}
FIELD_LABELS = {
    "announced": "Announced", "shoot_start": "Cameras rolled", "shoot_wrap": "Shoot wrapped", "teaser": "Teaser",
    "trailer": "Trailer", "bookings_open": "Bookings open", "premiere": "World premiere", "review_embargo": "Reviews drop",
    "previews": "Previews", "release": "In theatres", "ott": "On OTT",
}


def claim_tier(c: dict) -> int:
    o = c.get("origin_source")
    if o and o != "unknown":
        return registry.tier(o)
    return min(registry.tier(c["publisher_source"]) + 1, 5)


def origin_key(c: dict) -> str:
    o = c.get("origin_source")
    return o if o and o != "unknown" else f"unknown@{c['publisher_source']}"


def _d(s: str) -> dt.date:
    s = s[:10]
    if len(s) == 7:
        s += "-01"
    return dt.date.fromisoformat(s)


def _norm(v):
    if isinstance(v, list):
        return tuple(sorted(str(x).strip().lower() for x in v))
    return str(v).strip().lower()


# ---------- facts ----------
def merge_facts(claims: list) -> dict:
    by_field = defaultdict(list)
    for c in claims:
        by_field[c["field"]].append(c)
    out = {}
    for field, cs in by_field.items():
        groups = defaultdict(list)
        for c in cs:
            groups[_norm(c["value"])].append(c)
        ranked = []
        for _, g in groups.items():
            best = min(g, key=lambda c: (claim_tier(c), -_d(c["as_of"]).toordinal()))
            ranked.append((claim_tier(best), -_d(max(c["as_of"] for c in g)).toordinal(), -len({origin_key(c) for c in g}), best, g))
        ranked.sort(key=lambda r: r[:3])
        _, _, _, best, g = ranked[0]
        fact = {
            "value": best["value"],
            "sources": sorted({origin_key(c) for c in g}),
            "label": min((c["label"] for c in g), key=LABEL_RANK.get),
            "as_of": max(c["as_of"] for c in g),
        }
        if len(ranked) > 1:
            fact["conflicts"] = [{"value": r[3]["value"], "sources": sorted({origin_key(c) for c in r[4]}),
                                  "label": r[3]["label"], "as_of": max(c["as_of"] for c in r[4])} for r in ranked[1:]]
        out[field] = fact
    return out


# ---------- numbers ----------
def _mid(p: dict) -> float:
    return p["low"] if p.get("high") in (None, 0) else (p["low"] + p["high"]) / 2


def weighted_median(points: list) -> float:
    pts = sorted(points, key=_mid)
    weights = [TIER_WEIGHT[p["tier"]] for p in pts]
    half, acc = sum(weights) / 2, 0
    for p, w in zip(pts, weights):
        acc += w
        if acc >= half:
            return round(_mid(p), 2)
    return round(_mid(pts[-1]), 2)


def merge_box_office(claims: list) -> dict:
    groups = defaultdict(list)
    for c in claims:
        b = c["box_office"]
        key = "|".join([b["metric"], b["market"], b["period"], b["role"], b.get("basis", "unknown"), b.get("blocked_seats", "n/a")])
        groups[key].append(c)
    metrics = []
    for key, cs in groups.items():
        latest = {}
        for c in sorted(cs, key=lambda c: c["as_of"]):
            latest[origin_key(c)] = c  # one point per origin: its latest
        newest = max(_d(c["as_of"]) for c in latest.values())
        pts = []
        for ok, c in latest.items():
            if (newest - _d(c["as_of"])).days > STALE_DAYS[c["box_office"]["role"]]:
                continue
            b = c["box_office"]
            pts.append({"origin": ok, "origin_name": registry.short(ok) if not ok.startswith("unknown@") else f"Unnamed, via {registry.short(c['publisher_source'])}",
                        "publisher": c["publisher_source"], "low": b["low"], "high": b.get("high"), "is_floor": bool(b.get("is_floor")),
                        "as_of": c["as_of"], "url": c.get("url", ""), "tier": claim_tier(c), "label": c["label"]})
        b0 = cs[0]["box_office"]
        lo = min(p["low"] for p in pts)
        hi = max((p["high"] or p["low"]) for p in pts)
        spill = weighted_median(pts)
        metrics.append({
            "key": key, "metric": b0["metric"], "market": b0["market"], "period": b0["period"], "role": b0["role"],
            "basis": b0.get("basis", "unknown"), "blocked_seats": b0.get("blocked_seats", "n/a"), "currency": b0["currency"],
            "unit": {"USD": "million", "INR": "crore", "none": "count"}[b0["currency"]],
            "points": sorted(pts, key=lambda p: (p["tier"], -_d(p["as_of"]).toordinal())),
            "spill_value": spill, "range": [lo, hi],
            "spread_pct": round((hi - lo) / spill * 100, 1) if spill else 0.0,
            "as_of": newest.isoformat(),
        })
    metrics.sort(key=lambda m: (m["market"], m["metric"], m["period"]))

    gap = None
    for m in metrics:
        if m["role"] != "claimed":
            continue
        twin = next((t for t in metrics if t["role"] == "tracked" and t["metric"] == m["metric"] and t["market"] == m["market"]
                     and t["period"] == m["period"] and t["basis"] == m["basis"]), None)
        if twin:
            diff = m["spill_value"] - twin["spill_value"]
            gap = {"claimed": m["spill_value"], "tracked": twin["spill_value"], "diff": round(diff, 2),
                   "pct": round(diff / twin["spill_value"] * 100, 1), "currency": m["currency"], "metric": m["metric"],
                   "market": m["market"], "period": m["period"]}

    days = sorted((m for m in metrics if m["metric"] == "day_collection" and m["role"] == "tracked" and m["period"].startswith("day:")),
                  key=lambda m: m["period"])
    daywise = None
    if days:
        daywise = {"market": days[0]["market"], "currency": days[0]["currency"], "basis": days[0]["basis"],
                   "days": [{"date": m["period"][4:], "value": m["spill_value"]} for m in days]}
    return {"metrics": metrics, "claim_gap": gap, "daywise": daywise}


# ---------- reviews, feed, timeline ----------
def merge_reviews(claims: list) -> list:
    groups = defaultdict(list)
    for c in claims:
        r = c["review"]
        groups[(r["site"], r.get("kind", "critics"))].append(c)
    out = []
    for (site, kind), cs in groups.items():
        newest = max(c["as_of"] for c in cs)
        current = [c for c in cs if c["as_of"] == newest]
        best = max(current, key=lambda c: (c["review"].get("count") or 0, -claim_tier(c)))
        entry = {"site": site, "kind": kind, "score": best["review"]["score"], "count": best["review"].get("count"),
                 "as_of": newest, "sources": sorted({origin_key(c) for c in current})}
        others = sorted({c["review"]["score"] for c in current if c["review"]["score"] != entry["score"]})
        if others:
            entry["conflicts"] = others
        out.append(entry)
    return out


def _tokens(s: str) -> set:
    return set(re.findall(r"[a-z0-9₹$]+", s.lower()))


def merge_feed(claims: list, limit: int = 20) -> list:
    out = []
    for c in sorted(claims, key=lambda c: (c["as_of"], -claim_tier(c)), reverse=True):
        t = _tokens(c["news"]["headline"])
        if any(len(t & _tokens(o["headline"])) / max(len(t | _tokens(o["headline"])), 1) > 0.6 for o in out):
            continue
        src = origin_key(c) if not origin_key(c).startswith("unknown@") else c["publisher_source"]
        via = c["publisher_source"] if c["publisher_source"] != src else None
        out.append({"label": c["label"], "headline": c["news"]["headline"], "category": c["news"]["category"],
                    "source": src, "source_name": registry.short(src) + (f", via {registry.short(via)}" if via else ""),
                    "url": c.get("url", ""), "as_of": c["as_of"]})
    return out[:limit]


def merge_timeline(event_claims: list, facts: dict, today: dt.date) -> list:
    events = []
    for c in event_claims:
        e = c["event"]
        events.append({"type": e["type"], "date": e["date"], "note": e.get("note", ""), "label": c["label"], "tier": claim_tier(c)})
    rel = {}
    for field, note in (("release.india", "India"), ("release.us", "North America")):
        if field in facts:
            rel.setdefault(facts[field]["value"], []).append((note, facts[field]["label"]))
    for date, items in rel.items():
        label = min((l for _, l in items), key=LABEL_RANK.get)
        events.append({"type": "release", "date": date, "note": " & ".join(n for n, _ in items), "label": label, "tier": 1})
    if "release.india_previews" in facts:
        f = facts["release.india_previews"]
        events.append({"type": "previews", "date": f["value"], "note": "India paid previews", "label": f["label"], "tier": 1})
    if "release.ott" in facts:
        events.append({"type": "ott", "date": facts["release.ott"]["value"], "note": "", "label": facts["release.ott"]["label"], "tier": 3})
    # dedupe: same type + same note within 3 days -> keep best tier
    events.sort(key=lambda e: (e["type"], e["tier"]))
    kept = []
    for e in events:
        if any(k["type"] == e["type"] and k["note"] == e["note"] and abs((_d(k["date"]) - _d(e["date"])).days) <= 3 for k in kept):
            continue
        kept.append(e)
    kept.sort(key=lambda e: _d(e["date"]))
    out = []
    for e in kept:
        state = "done" if _d(e["date"]) <= today else "upcoming"
        out.append({"type": e["type"], "label": FIELD_LABELS.get(e["type"], e["type"]), "date": e["date"], "state": state,
                    "note": e["note"], "confidence": e["label"]})
    done = [i for i, e in enumerate(out) if e["state"] == "done"]
    if done:
        out[done[-1]]["state"] = "current"
    return out


def status(facts: dict, today: dt.date, market: str = "india") -> dict:
    field = "release.india" if market == "india" and "release.india" in facts else "release.us"
    if field not in facts:
        return {"phase": "announced", "label": "Announced", "days_to_release": None, "day_number": None}
    rel = _d(facts[field]["value"])
    if today < rel:
        n = (rel - today).days
        return {"phase": "pre_release", "label": f"Releasing in {n} day{'s' if n != 1 else ''}", "days_to_release": n, "day_number": None}
    n = (today - rel).days + 1
    return {"phase": "in_theatres", "label": f"In theatres · Day {n}", "days_to_release": None, "day_number": n}


def fallback_verdict(page: dict) -> dict:
    """Plain template used when no LLM verdict is available."""
    na = next((m for m in page["box_office"]["metrics"] if m["metric"] == "opening_weekend_forecast" and m["market"] == "north_america"), None)
    if page["box_office"].get("claim_gap") and page["box_office"]["claim_gap"]["pct"] > 10:
        g = page["box_office"]["claim_gap"]
        return {"headline": "Claims running ahead", "line": f"Studio figure is {g['pct']}% above what trackers see.", "generated_by": "template"}
    if na:
        tight = na["spread_pct"] < 35
        return {"headline": "Trackers broadly agree" if tight else "Forecasts all over the map",
                "line": f"Opening forecasts range ${na['range'][0]:g}M to ${na['range'][1]:g}M from {len(na['points'])} sources.",
                "generated_by": "template"}
    return {"headline": "Early days", "line": "Not enough numbers yet for a verdict.", "generated_by": "template"}


# ---------- main ----------
def build_page(slug: str, claims: list, today: dt.date | None = None, buzz: dict | None = None) -> dict:
    today = today or dt.date.today()
    f = registry.film(slug)
    claims = [c for c in claims if c["film"] == slug]
    by = defaultdict(list)
    for c in claims:
        by["facts" if c["field"].startswith(("meta.", "release.")) else c["field"]].append(c)

    facts = merge_facts(by["facts"])
    cast_claim = min(by["cast"], key=lambda c: (claim_tier(c), -_d(c["as_of"]).toordinal())) if by["cast"] else None
    page = {
        "slug": slug,
        "title": f["title"],
        "updated_at": today.isoformat(),
        "status": status(facts, today),
        "meta": {k.split(".", 1)[1]: v for k, v in facts.items() if k.startswith("meta.")},
        "release": {k.split(".", 1)[1]: v for k, v in facts.items() if k.startswith("release.")},
        "cast": [{"name": x["name"], "role": x.get("role", "")} for x in sorted(cast_claim["cast"], key=lambda x: x.get("billing", 99))] if cast_claim else [],
        "box_office": merge_box_office(by["box_office"]) if by["box_office"] else {"metrics": [], "claim_gap": None, "daywise": None},
        "reviews": merge_reviews(by["review_score"]),
        "feed": merge_feed(by["news"]),
        "timeline": merge_timeline(by["event"], facts, today),
        "buzz": buzz or {},
        "sources_used": sorted({origin_key(c).split("@")[0] for c in claims} | {c["publisher_source"] for c in claims}),
    }
    page["verdict"] = fallback_verdict(page)
    return page
