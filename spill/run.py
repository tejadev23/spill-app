"""SPILL pipeline CLI.

  python -m spill.run collect  [--film SLUG]          fetch new docs into data/raw/
  python -m spill.run extract  [--film SLUG]          Claude turns new docs into claims (data/claims/)
  python -m spill.run merge    [--film SLUG] [--llm-verdict]   claims -> data/films/<slug>.json
  python -m spill.run all      [--film SLUG] [--llm-verdict]   all three
  python -m spill.run seed                            load hand-checked seed claims (no internet / API needed)

Schedule `all` every 15 minutes (cron, GitHub Actions, or a small server).
"""
import argparse
import datetime as dt
import json
import sys

from jsonschema import Draft202012Validator

from . import merge, registry
from .collectors import ALL as COLLECTORS, doc_id, youtube_stats

DATA = registry.DATA


def _jsonl_read(path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def _jsonl_append(path, rows):
    """Append rows, skipping exact duplicates already in the file (re-runs must not pile up claims)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    have = set(path.read_text().splitlines()) if path.exists() else set()
    with path.open("a") as fh:
        for r in rows:
            line = json.dumps(r, ensure_ascii=False, sort_keys=True)
            if line not in have:
                fh.write(line + "\n")
                have.add(line)


def collect(slug: str):
    film = registry.film(slug)
    seen_path = DATA / "state" / "seen.json"
    seen = set(json.loads(seen_path.read_text())) if seen_path.exists() else set()
    new = 0
    for name, fn in COLLECTORS.items():
        try:
            for doc in fn(film):
                did = doc_id(doc)
                if did in seen and name != "tmdb":  # wikipedia URLs carry the revision, so unchanged pages are skipped
                    continue
                if name == "tmdb" and doc.get("media"):
                    (DATA / "media").mkdir(parents=True, exist_ok=True)
                    (DATA / "media" / f"{slug}.json").write_text(json.dumps(doc["media"], indent=2))
                if name == "tmdb" and doc.get("trailers"):
                    stats = youtube_stats(doc["trailers"])
                    if stats:
                        (DATA / "buzz").mkdir(parents=True, exist_ok=True)
                        (DATA / "buzz" / f"{slug}.json").write_text(json.dumps({"trailers": stats, "as_of": dt.date.today().isoformat()}, indent=2))
                seen.add(did)
                out = DATA / "raw" / slug / f"{did}.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps({**doc, "id": did, "status": "new"}, ensure_ascii=False, indent=1))
                new += 1
        except Exception as e:  # one broken source must not stop the run
            print(f"  ! collector {name} failed: {e}", file=sys.stderr)
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    seen_path.write_text(json.dumps(sorted(seen)))
    print(f"[collect] {slug}: {new} new docs")


def extract_new(slug: str):
    from .extract import extract
    raw_dir = DATA / "raw" / slug
    kept = rejected = 0
    for p in sorted(raw_dir.glob("*.json")) if raw_dir.exists() else []:
        doc = json.loads(p.read_text())
        if doc.get("status") != "new":
            continue
        try:
            ok, bad = extract(doc)
        except Exception as e:
            print(f"  ! extract failed for {p.name}: {e}", file=sys.stderr)
            continue
        _jsonl_append(DATA / "claims" / f"{slug}.jsonl", ok)
        _jsonl_append(DATA / "claims" / f"{slug}.rejected.jsonl", bad)
        kept, rejected = kept + len(ok), rejected + len(bad)
        doc["status"] = "done"
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    print(f"[extract] {slug}: {kept} claims kept, {rejected} rejected")


def merge_one(slug: str, llm_verdict: bool = False, today: dt.date | None = None):
    claims = _jsonl_read(DATA / "claims" / f"{slug}.jsonl")
    buzz_p = DATA / "buzz" / f"{slug}.json"
    page = merge.build_page(slug, claims, today=today, buzz=json.loads(buzz_p.read_text()) if buzz_p.exists() else None)
    film = registry.film(slug)
    media_p = DATA / "media" / f"{slug}.json"
    if film.get("backdrop_url"):  # your own licensed image wins
        page["media"] = {"backdrop": film["backdrop_url"], "credit": film.get("backdrop_credit", "")}
    elif media_p.exists():
        page["media"] = json.loads(media_p.read_text())
    if llm_verdict:
        try:
            from .verdict import write
            page["verdict"] = write(page)
        except Exception as e:
            print(f"  ! LLM verdict failed, using template: {e}", file=sys.stderr)
    schema = json.loads((registry.ROOT / "schema" / "film.schema.json").read_text())
    errors = [f"{list(e.path)}: {e.message}" for e in Draft202012Validator(schema).iter_errors(page)]
    if errors:
        raise SystemExit(f"[merge] {slug}: page failed schema:\n" + "\n".join(errors))
    out = DATA / "films" / f"{slug}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(page, ensure_ascii=False, indent=2))
    print(f"[merge] {slug}: {len(claims)} claims -> {out.relative_to(registry.ROOT)}")
    return page


def seed():
    """Replace claims with the hand-checked seed set (data/seed/*.claims.jsonl), validated like Claude's output."""
    from .extract import clean
    for f in registry.films():
        src = DATA / "seed" / f"{f['slug']}.claims.jsonl"
        if not src.exists():
            continue
        rows = _jsonl_read(src)
        ok, bad = [], []
        for r in rows:
            o, b = clean([dict(r)], {"publisher_source": r["publisher_source"], "url": r.get("url", ""), "published": r["as_of"]})
            ok += o
            bad += b
        if bad:
            raise SystemExit(f"[seed] {f['slug']}: {len(bad)} invalid seed claims:\n" + "\n".join(json.dumps(b)[:300] for b in bad))
        dest = DATA / "claims" / f"{f['slug']}.jsonl"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in ok))
        print(f"[seed] {f['slug']}: {len(ok)} claims")


def build_web():
    """Write web/films.js so web/index.html works by just opening it (no server needed)."""
    data, order = {}, []
    for f in registry.films():
        page = DATA / "films" / f"{f['slug']}.json"
        if page.exists():
            data[f["slug"]] = json.loads(page.read_text())
            order.append({"slug": f["slug"], "short": f.get("short", f["title"]), "theme": f.get("theme")})
    names = {s["id"]: s.get("short") or s["name"] for s in registry.sources()["sources"]}
    js = ("window.SPILL_FILMS = " + json.dumps(order, ensure_ascii=False) + ";\n"
          "window.SPILL_SOURCES = " + json.dumps(names, ensure_ascii=False) + ";\n"
          "window.SPILL_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n")
    (registry.ROOT / "web" / "films.js").write_text(js)
    print(f"[web] web/films.js: {len(data)} films")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="spill")
    ap.add_argument("step", choices=["collect", "extract", "merge", "all", "seed"])
    ap.add_argument("--film", help="film slug (default: all films)")
    ap.add_argument("--llm-verdict", action="store_true", help="let Claude write the verdict line")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.today) if a.today else None
    slugs = [a.film] if a.film else [f["slug"] for f in registry.films()]
    if a.step == "seed":
        seed()
        slugs_to_merge = slugs
    else:
        slugs_to_merge = slugs if a.step in ("merge", "all") else []
    for s in slugs:
        if a.step in ("collect", "all"):
            collect(s)
        if a.step in ("extract", "all"):
            extract_new(s)
    for s in slugs_to_merge:
        merge_one(s, llm_verdict=a.llm_verdict, today=today)
    if slugs_to_merge:
        build_web()


if __name__ == "__main__":
    main()
