"""Collectors fetch raw material. Each yields Doc dicts:
  {publisher_source, url, title, published (YYYY-MM-DD), text | image_path, kind: 'text'|'image'|'claims'}
Structured APIs (TMDB, YouTube) skip the LLM and yield ready-made claims (kind='claims').
Run these on your own machine or server: they need open internet.
"""
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import quote

from . import registry

UA = {"User-Agent": "SPILL/0.1 (film tracker; contact: you@example.com)"}
TODAY = dt.date.today().isoformat()


def doc_id(doc: dict) -> str:
    key = doc.get("url") or doc.get("image_path") or doc.get("text", "")[:500]
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _date(struct_time) -> str:
    try:
        return dt.date(*struct_time[:3]).isoformat()
    except Exception:
        return TODAY


def _decode_google_news(url: str) -> str:
    """Google News RSS links are encoded redirects; turn them into the publisher's real URL when possible."""
    if "news.google.com" not in url:
        return url
    try:
        import googlenewsdecoder as g
        fn = getattr(g, "gnewsdecoder", None) or getattr(g, "new_decoderv1")
        res = fn(url)
        if res and res.get("status") and res.get("decoded_url"):
            return res["decoded_url"]
    except Exception:
        pass
    return url


def article_text(url: str, fallback: str) -> tuple[str, str]:
    """Full article text via trafilatura (after decoding Google News links). Returns (text, real_url).
    Falls back to the feed headline + summary when the page can't be fetched."""
    real = _decode_google_news(url)
    try:
        import trafilatura
        html = trafilatura.fetch_url(real)
        text = trafilatura.extract(html) if html else None
        if text and len(text) > 400:
            return text[:12000], real
    except Exception:
        pass
    return fallback, real


def google_news(film: dict, days: int = 3):
    """Discovery: Google News RSS per search term. Publisher is mapped from the item's source domain."""
    import feedparser
    for term in film["search_terms"]:
        url = f"https://news.google.com/rss/search?q={quote(term)}+when:{days}d&hl=en-IN&gl=IN&ceid=IN:en"
        feed = feedparser.parse(url, agent=UA["User-Agent"])
        for e in feed.entries:
            src = e.get("source") or {}
            src_href = (src.get("href") if hasattr(src, "get") else "") or e.link
            pub = registry.source_for_url(src_href)
            if pub == "blocked":
                continue
            # Full text is fetched later, only for the docs chosen for extraction (see run.extract_new).
            yield {"kind": "text", "publisher_source": pub, "url": e.link, "title": e.title,
                   "source_domain": registry.host(src_href), "source_name": (src.get("title") if hasattr(src, "get") else ""),
                   "published": _date(getattr(e, "published_parsed", None)),
                   "text": f"{e.title}\n\n{getattr(e, 'summary', '')}", "needs_fetch": True}


def trade_rss(film: dict):
    """Direct RSS from trade outlets in the registry (access 'rss:<url>'), filtered to the film's title."""
    import feedparser
    needle = film["title"].lower().replace(":", "")
    for s in registry.sources()["sources"]:
        if not s["access"].startswith("rss:"):
            continue
        feed = feedparser.parse(s["access"][4:], agent=UA["User-Agent"])
        for e in feed.entries:
            blob = f"{e.title} {getattr(e, 'summary', '')}".lower().replace(":", "")
            if needle in blob:
                yield {"kind": "text", "publisher_source": s["id"], "url": e.link, "title": e.title,
                       "published": _date(getattr(e, "published_parsed", None)),
                       "text": f"{e.title}\n\n{getattr(e, 'summary', '')}", "needs_fetch": True}


def wikipedia(film: dict):
    """Wikitext of the film page (infobox, cast, release, box office). The LLM reads it like any article."""
    import requests
    r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=30, params={
        "action": "query", "prop": "revisions", "rvprop": "content|timestamp", "rvslots": "main",
        "format": "json", "formatversion": 2, "titles": film["wiki_title"].replace("_", " ")})
    page = r.json()["query"]["pages"][0]
    rev = page["revisions"][0]
    yield {"kind": "text", "publisher_source": "wikipedia",
           "url": f"https://en.wikipedia.org/wiki/{film['wiki_title']}#rev-{rev['timestamp']}",
           "title": page["title"], "published": rev["timestamp"][:10],
           "text": rev["slots"]["main"]["content"][:20000]}


def tmdb(film: dict):
    """TMDB -> claims directly (structured, no LLM needed). Needs TMDB_API_KEY (v3)."""
    import requests
    key = os.environ.get("TMDB_API_KEY")
    if not key:
        return
    base = "https://api.themoviedb.org/3"
    tid = film.get("tmdb_id")
    if not tid:
        res = requests.get(f"{base}/search/movie", params={"api_key": key, "query": film["title"], "year": 2026}, timeout=30).json()
        if not res.get("results"):
            return
        tid = res["results"][0]["id"]
    m = requests.get(f"{base}/movie/{tid}", timeout=30, params={
        "api_key": key, "append_to_response": "credits,videos,release_dates"}).json()
    url = f"https://www.themoviedb.org/movie/{tid}"
    common = {"film": film["slug"], "origin_source": "tmdb", "publisher_source": "tmdb", "url": url,
              "label": "confirmed", "as_of": TODAY, "evidence": "TMDB API"}
    claims = []
    if m.get("runtime"):
        claims.append({**common, "field": "meta.runtime_min", "value": m["runtime"]})
    if m.get("genres"):
        claims.append({**common, "field": "meta.genres", "value": [g["name"] for g in m["genres"]]})
    crew = m.get("credits", {}).get("crew", [])
    directors = [c["name"] for c in crew if c.get("job") == "Director"]
    if directors:
        claims.append({**common, "field": "meta.directors", "value": directors})
    cast = m.get("credits", {}).get("cast", [])[:12]
    if cast:
        claims.append({**common, "field": "cast", "cast": [{"name": c["name"], "role": c.get("character", ""), "billing": i + 1} for i, c in enumerate(cast)]})
    for rd in m.get("release_dates", {}).get("results", []):
        theatrical = [x for x in rd["release_dates"] if x.get("type") in (2, 3)]
        if not theatrical:
            continue
        date = min(x["release_date"][:10] for x in theatrical)
        if rd["iso_3166_1"] == "US":
            claims.append({**common, "field": "release.us", "value": date})
        if rd["iso_3166_1"] == "IN":
            claims.append({**common, "field": "release.india", "value": date})
            cert = next((x["certification"] for x in theatrical if x.get("certification")), None)
            if cert:
                claims.append({**common, "field": "meta.certificate_india", "value": cert})
    trailers = [v["key"] for v in m.get("videos", {}).get("results", []) if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")]
    img = "https://image.tmdb.org/t/p/"
    media = {"backdrop": img + "w1280" + m["backdrop_path"] if m.get("backdrop_path") else None,
             "poster": img + "w500" + m["poster_path"] if m.get("poster_path") else None,
             "credit": "TMDB (themoviedb.org). Used under TMDB's terms; studio artwork belongs to its owners."}
    yield {"kind": "claims", "publisher_source": "tmdb", "url": url, "published": TODAY, "claims": claims, "trailers": trailers, "media": media}


def youtube_stats(video_ids: list[str]) -> dict:
    """Trailer views/likes. 1 quota unit per call (videos.list). Needs YOUTUBE_API_KEY."""
    import requests
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key or not video_ids:
        return {}
    r = requests.get("https://www.googleapis.com/youtube/v3/videos", timeout=30, params={
        "part": "statistics,snippet", "id": ",".join(video_ids[:50]), "key": key}).json()
    return {v["id"]: {"title": v["snippet"]["title"], "published": v["snippet"]["publishedAt"][:10],
                      "views": int(v["statistics"].get("viewCount", 0)), "likes": int(v["statistics"].get("likeCount", 0))}
            for v in r.get("items", [])}


def inbox(film: dict):
    """Manual drop folder for things with no API: X posts, Instagram posters (screenshots), WhatsApp forwards.
    data/inbox/<slug>/<anything>.txt|.md|.png|.jpg   Optional header lines in text files:
      source: x_analysts
      url: https://x.com/...
      date: 2026-12-10
    For images, put the same header in a sidecar <name>.meta.txt."""
    folder = registry.DATA / "inbox" / film["slug"]
    if not folder.exists():
        return
    for p in sorted(folder.iterdir()):
        if p.name.endswith(".meta.txt") or p.name.startswith("."):
            continue
        meta_file = p.with_name(p.stem + ".meta.txt") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else p
        header, body = _parse_header(meta_file.read_text() if meta_file.exists() else "")
        doc = {"publisher_source": header.get("source", "x_analysts"), "url": header.get("url", f"inbox://{p.name}"),
               "title": p.name, "published": header.get("date", TODAY)}
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            yield {**doc, "kind": "image", "image_path": str(p), "text": body}
        else:
            yield {**doc, "kind": "text", "text": body}


def _parse_header(text: str):
    header, lines = {}, text.splitlines()
    i = 0
    while i < len(lines) and ":" in lines[i] and lines[i].split(":", 1)[0].strip() in ("source", "url", "date"):
        k, v = lines[i].split(":", 1)
        header[k.strip()] = v.strip()
        i += 1
    return header, "\n".join(lines[i:]).strip()


def image_block(path: str) -> dict:
    media = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}[Path(path).suffix.lower()[1:]]
    return {"type": "image", "source": {"type": "base64", "media_type": media, "data": base64.b64encode(Path(path).read_bytes()).decode()}}


ALL = {"google_news": google_news, "trade_rss": trade_rss, "wikipedia": wikipedia, "tmdb": tmdb, "inbox": inbox}
