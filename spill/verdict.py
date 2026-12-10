"""Optional: Claude writes the card's verdict line from the merged page. It may only use numbers already in the page."""
import json
import os

MODEL = os.environ.get("SPILL_VERDICT_MODEL", "claude-sonnet-5-5")

SYSTEM = """You write the one-line verdict on a SPILL film card. SPILL has no PR loyalty: blunt, fair, fun.
Input is the film's merged data. Output JSON only: {"headline": "...", "line": "..."}.
- headline: max 5 words, a take (e.g. "Holding, not flying", "Forecasts all over the map").
- line: max 22 words, the reason, citing at most two numbers that appear in the input. No new numbers, no maths beyond what's given.
- Pre-release: judge hype vs. evidence (forecast spread, presales, reviews). In theatres: judge trend and claim gap.
- Never call a projection a result. Never state rumours as fact."""


def write(page: dict, client=None) -> dict:
    import anthropic
    client = client or anthropic.Anthropic()
    slim = {k: page[k] for k in ("title", "status", "box_office", "reviews", "release")}
    slim["feed"] = page["feed"][:6]
    msg = client.messages.create(model=MODEL, max_tokens=300, system=SYSTEM,
                                 messages=[{"role": "user", "content": json.dumps(slim, ensure_ascii=False)}])
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    text = text[text.find("{"): text.rfind("}") + 1]
    out = json.loads(text)
    return {"headline": out["headline"][:60], "line": out["line"][:200], "generated_by": MODEL}
