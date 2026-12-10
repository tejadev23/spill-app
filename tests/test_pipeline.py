"""Run: python -m pytest -q   (no internet or API key needed)"""
import datetime as dt
import json
from types import SimpleNamespace

from spill import extract, merge, registry
from spill.run import _jsonl_read

TODAY = dt.date(2026, 12, 10)


def claims(slug):
    return _jsonl_read(registry.DATA / "seed" / f"{slug}.claims.jsonl")


def test_origin_counted_once_and_latest_wins():
    page = merge.build_page("avengers-doomsday", claims("avengers-doomsday"), today=TODAY)
    fc = next(m for m in page["box_office"]["metrics"] if m["metric"] == "opening_weekend_forecast")
    nrg = [p for p in fc["points"] if p["origin"] == "nrg"]
    assert len(nrg) == 1 and nrg[0]["low"] == 275  # NRG's Dec 4 update replaces its Nov 25 number


def test_blocked_seats_kept_separate():
    page = merge.build_page("avengers-doomsday", claims("avengers-doomsday"), today=TODAY)
    ab = {m["blocked_seats"]: m["spill_value"] for m in page["box_office"]["metrics"]
          if m["metric"] == "advance_booking" and m["period"] == "opening_weekend"}
    assert ab == {"included": 154.91, "excluded": 136.94}


def test_conflicts_surface_not_hidden():
    page = merge.build_page("dune-part-three", claims("dune-part-three"), today=TODAY)
    assert page["release"]["india"]["value"] == "2026-12-18"          # official beats tracker listing
    assert page["release"]["india"]["conflicts"][0]["value"] == "2026-12-16"
    assert page["reviews"][0]["score"] == 73 and page["reviews"][0]["conflicts"] == [77]


def test_claim_gap():
    base = {"film": "avengers-doomsday", "field": "box_office", "label": "reported", "as_of": "2026-12-20", "evidence": "x"}
    bo = {"metric": "day_collection", "market": "india", "period": "day:2026-12-17", "basis": "net", "currency": "INR"}
    cs = [{**base, "origin_source": "studio_official", "publisher_source": "instagram", "box_office": {**bo, "role": "claimed", "low": 80}},
          {**base, "origin_source": "sacnilk", "publisher_source": "sacnilk", "box_office": {**bo, "role": "tracked", "low": 64}}]
    gap = merge.build_page("avengers-doomsday", cs, today=TODAY)["box_office"]["claim_gap"]
    assert gap["diff"] == 16 and gap["pct"] == 25.0


def test_extract_with_fake_claude():
    fake_claim = {"film": "dune-part-three", "field": "box_office", "origin_source": "nrg", "publisher_source": "WRONG",
                  "label": "reported", "as_of": "2026-12-09", "evidence": "NRG via Deadline",
                  "box_office": {"metric": "opening_weekend_forecast", "market": "north_america", "period": "opening_weekend",
                                 "role": "projection", "currency": "USD", "low": 95, "high": 105}}
    bad_claim = {"film": "some-other-film", "field": "news", "origin_source": "deadline", "publisher_source": "x",
                 "label": "reported", "as_of": "2026-12-09", "evidence": "x", "news": {"headline": "x", "category": "other"}}
    block = SimpleNamespace(type="tool_use", name="record_claims", input={"claims": [fake_claim, bad_claim]})
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[block])))
    doc = {"kind": "text", "publisher_source": "deadline", "url": "https://deadline.com/x", "published": "2026-12-09", "title": "t", "text": "..."}
    ok, bad = extract.extract(doc, client=client)
    assert len(ok) == 1 and ok[0]["publisher_source"] == "deadline"   # publisher pinned to where we read it
    assert len(bad) == 1


def test_domain_mapping():
    assert registry.source_for_url("https://www.deadline.com/2026/12/x") == "deadline"
    assert registry.source_for_url("https://randomblog.xyz/a") == "web_other"
