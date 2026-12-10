# SPILL: the no-PR film tracker

Every number about a film, next to who said it. SPILL doesn't pick a favourite source. It shows the spread, labels every update *Confirmed / Reported / Rumour*, and calls out when studio claims run ahead of tracked numbers.

Tracking now: **Avengers: Doomsday** and **Dune: Part Three** (both 18 Dec 2026, "Dunesday").

## How it works

```
 COLLECT                    EXTRACT (Claude)                 MERGE (plain code)             SHOW
 Google News RSS ─┐         one doc in → list of claims      claims → film page JSON        web/index.html
 Trade RSS feeds ─┤   ┌──►  {field, value/number, origin,  ─► trust tiers, conflicts,   ─►  film cards
 Wikipedia ───────┤   │      publisher, label, as_of}        SPILL figure, claim gap
 Inbox (X, Insta  ├───┘     validated against schema         + optional Claude verdict line
  screenshots) ───┤
 TMDB / YouTube ──┴──────── (structured → claims directly, no LLM)
```

**Why it's split this way:** Claude is great at reading messy text and screenshots ("Deadline says NRG has it at $270M+") and turning them into structured claims. Picking which number to trust and doing arithmetic is done in code, so the same claims always produce the same page and every figure can be audited back to its source.

## The key ideas

| Idea | What it means |
|---|---|
| **Origin vs publisher** | Business Today reporting Sacnilk's numbers counts as *Sacnilk*. Ten outlets re-reporting NRG count once. |
| **Trust tiers** | 1 official → 2 trackers/research/databases → 3 trade press/forecasters → 4 aggregators → 5 social. See `config/sources.json`. |
| **Box office roles** | `claimed` (studio says) vs `tracked` (independent measurement) vs `projection` (forecast). Never mixed. |
| **SPILL figure** | Trust-weighted median of each origin's latest number. The card shows the full range too. |
| **Claim gap** | Claimed vs tracked for the same day/market/basis, e.g. "+26% above tracked". |
| **Conflicts stay visible** | Two runtimes, two release dates, two RT scores: the winner is shown, the rest are kept as conflicts. |
| **Blocked seats** | India advance bookings with and without blocked seats are separate numbers, never blended. |

## Files

```
config/sources.json      every source: kind, tier, what it can fill, how to access it, domain map
config/films.json        films on the board (add a film here)
schema/claim.schema.json what Claude must output (one claim)
schema/film.schema.json  what a film page looks like
prompts/extract_system.md  the extractor's instructions
spill/collectors.py      Google News, trade RSS, Wikipedia, TMDB, YouTube, inbox
spill/extract.py         Claude call (forced tool use) + validation
spill/merge.py           claims → page (tiers, conflicts, ranges, claim gap, timeline)
spill/verdict.py         optional Claude-written verdict line
spill/run.py             CLI
data/seed/               hand-checked claims for both films (from 10 Dec 2026 research)
data/films/              output pages the website reads
data/inbox/<slug>/       drop X posts / Instagram poster screenshots here
web/index.html           the film cards, rendered from data/films/*.json
web/themes.js            per-film themes: the animated world behind each film's page
```

## Film themes

Every film gets its own world. The palette and font live in the film's `theme` block in `config/films.json`; the moving scene is drawn by an `effect` in `web/themes.js`.

| Film | Effect | Look |
|---|---|---|
| Avengers: Doomsday | `arcane` | Emerald sorcery: rising embers, a rotating sigil ring, green lightning, a stone staircase climbing to a glowing archway. Cinzel display type. |
| Dune: Part Three | `sandstorm` | Low desert sun with heat haze, drifting dunes, wind-blown sand that gusts in waves. Syncopate display type. |

Switching films plays a transition (a green flash or a sand gust). Users who turn on "reduce motion" get a still frame.

**Character art in the background:** the themes are original drawings and never include the films' characters. To show the real Doom or Paul, set `TMDB_API_KEY`. The TMDB collector saves each film's official backdrop, and the page lays it behind the scene, tinted to the theme. Or set `backdrop_url` (plus `backdrop_credit`) in `films.json` to an image you have the rights to use.

**New film, new theme:** add a `theme` block (copy one and change the colours). Reuse `arcane` or `sandstorm`, or write a new effect in `themes.js`: an object with `scene()` (returns SVG/HTML for the static layer) and `start(canvas)` (animates, returns a stop function).

## Run it

Open the folder in Cursor (File → Open Folder), then in its terminal:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add ANTHROPIC_API_KEY (and TMDB/YouTube keys if you have them)
set -a; source .env; set +a

python -m pytest -q                       # tests, no keys needed
python -m spill.run seed                  # load the hand-checked seed data
python -m spill.run all --llm-verdict     # live: collect → extract → merge
python -m http.server 8000                # open http://localhost:8000/web/
```

**Host it free on GitHub Pages:** repo Settings → Pages → deploy from branch `main`, folder `/ (root)`. The site is then at `https://<you>.github.io/spill-app/web/`.

Schedule `all` every 15 minutes with cron or the included GitHub Action (`.github/workflows/refresh.yml`, add the keys as repo secrets).

**Cost guide:** extraction uses Claude Haiku (the cheapest model), about 3–5k input tokens per article, and only new articles are sent. Verdicts use Sonnet, one call per film per run; pass `--llm-verdict` only every few hours if you want it cheaper. Check current API pricing and set a spend limit in the Claude Console.

## Add a film

1. Add an entry to `config/films.json` (slug, title, Wikipedia title, search terms, official handles).
2. Run `python -m spill.run all --film <slug>`.

## Sources with no API (use the inbox)

Producer collection posters on Instagram and trade analysts on X: screenshot or copy the post into `data/inbox/<slug>/`. Text files can start with a header:

```
source: studio_official
url: https://www.instagram.com/p/...
date: 2026-12-18
```

Images need the same header in a sidecar `<name>.meta.txt`. Claude reads the poster, and a studio poster becomes a `claimed` number, which feeds the claim gap.

## Legal checklist before launch

- **TMDB:** free key is non-commercial. Email TMDB for a commercial licence before launch, and show the TMDB attribution.
- **Trackers (Sacnilk etc.):** cite and link their numbers; don't republish their tables wholesale.
- **BookMyShow/District:** no public API, and scraping breaks their terms. Use manual entry, or get a lawyer to sign off before building occupancy tracking.
- **Rumours:** always labelled, always attributed. The `rumour` label is what keeps "spill everything" from being defamation.

## Roadmap

1. **Now:** 2 films, seed + live pipeline, web cards.
2. **Next:** 10 upcoming big releases (Indian and Hollywood), daily-collection day bars, buzz score from trailer views.
3. **Then:** source track records (who was closest after release → better weights), user theatre check-ins, own occupancy tracking.
