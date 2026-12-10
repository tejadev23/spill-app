"""Claude reads one Doc and returns claims via a forced tool call. Code validates every claim against the schema."""
import json
import os

from jsonschema import Draft202012Validator

from . import registry
from .collectors import image_block

MODEL = os.environ.get("SPILL_EXTRACT_MODEL", "claude-haiku-5-5")
SYSTEM = (registry.ROOT / "prompts" / "extract_system.md").read_text()
CLAIM_SCHEMA = json.loads((registry.ROOT / "schema" / "claim.schema.json").read_text())
_validator = Draft202012Validator(CLAIM_SCHEMA)

TOOL = {
    "name": "record_claims",
    "description": "Record every claim the text supports about the tracked films. Empty list if none.",
    "input_schema": {
        "type": "object",
        "required": ["claims"],
        "properties": {"claims": {"type": "array", "items": {k: v for k, v in CLAIM_SCHEMA.items() if not k.startswith("$")}}},
    },
}


def _client():
    import anthropic
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment


def build_user_content(doc: dict) -> list:
    films = "\n".join(f"- {f['slug']}: {f['title']}" for f in registry.films())
    src = registry.source(doc["publisher_source"]) or {"id": doc["publisher_source"], "kind": "aggregator"}
    kind = registry.sources()["kinds"].get(src.get("kind"), {})
    header = (
        f"FILMS:\n{films}\n\n"
        f"SOURCE: {json.dumps({**src, 'tier': kind.get('tier'), 'kind_desc': kind.get('desc')})}\n"
        f"URL: {doc.get('url')}\nPUBLISHED: {doc.get('published')}\nTITLE: {doc.get('title')}\n\n"
        f"REGISTRY:\n{registry.registry_brief()}\n\nTEXT:\n"
    )
    content = []
    if doc["kind"] == "image":
        content.append(image_block(doc["image_path"]))
    content.append({"type": "text", "text": header + (doc.get("text") or "(see image)")})
    return content


def clean(raw_claims: list, doc: dict) -> tuple[list, list]:
    """Keep only valid claims about tracked films; pin publisher/url to the doc we actually read."""
    slugs = {f["slug"] for f in registry.films()}
    ok, bad = [], []
    for c in raw_claims:
        c["publisher_source"] = doc["publisher_source"]
        c.setdefault("url", doc.get("url", ""))
        c.setdefault("as_of", doc.get("published"))
        if c.get("origin_source") and not registry.source(c["origin_source"]) and c["origin_source"] != "unknown":
            c["origin_source"] = "unknown"
        errors = [e.message for e in _validator.iter_errors(c)]
        if c.get("film") not in slugs:
            errors.append("film not tracked")
        if c["field"] == "box_office" and "box_office" not in c:
            errors.append("box_office claim without box_office object")
        (bad if errors else ok).append({**c, "_errors": errors} if errors else c)
    return ok, bad


def extract(doc: dict, client=None) -> tuple[list, list]:
    """Returns (valid_claims, rejected_claims)."""
    if doc["kind"] == "claims":
        return clean(doc["claims"], doc)
    client = client or _client()
    msg = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": "record_claims"},
        messages=[{"role": "user", "content": build_user_content(doc)}],
    )
    for block in msg.content:
        if block.type == "tool_use" and block.name == "record_claims":
            return clean(block.input.get("claims", []), doc)
    return [], []
