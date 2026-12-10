"""Loads the source registry and film list, and answers 'how much do we trust this source?'."""
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"


@lru_cache
def sources() -> dict:
    return json.loads((CONFIG / "sources.json").read_text())


@lru_cache
def films() -> list[dict]:
    return json.loads((CONFIG / "films.json").read_text())["films"]


def film(slug: str) -> dict:
    for f in films():
        if f["slug"] == slug:
            return f
    raise KeyError(f"Unknown film slug: {slug}")


def source(source_id: str) -> dict | None:
    for s in sources()["sources"]:
        if s["id"] == source_id:
            return s
    return None


def kind(source_id: str) -> dict:
    s = source(source_id)
    return sources()["kinds"][s["kind"]] if s else {"tier": 5, "default_label": "rumour", "box_office_role": "projection"}


def tier(source_id: str) -> int:
    return kind(source_id)["tier"]


def name(source_id: str) -> str:
    s = source(source_id)
    return s["name"] if s else source_id


def short(source_id: str) -> str:
    """Display name for cards."""
    s = source(source_id)
    return (s.get("short") or s["name"]) if s else source_id


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def source_for_url(url: str) -> str:
    """Map an article URL to a source id via domain_map; unknown domains fall back to web_other."""
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if host in sources().get("blocklist", []):
        return "blocked"
    dm = sources()["domain_map"]
    for domain, sid in dm.items():
        if host == domain or host.endswith("." + domain):
            return sid
    return "web_other"


def registry_brief() -> str:
    """Compact list of every source for the extractor prompt, so it can name origins."""
    k = sources()["kinds"]
    lines = [f"{s['id']}: {s['name']} [{s['kind']}, tier {k[s['kind']]['tier']}]" for s in sources()["sources"]]
    return "\n".join(lines)
