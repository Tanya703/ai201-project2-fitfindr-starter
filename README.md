# FitFindr 🛍️

**Find secondhand pieces and get outfit ideas based on your own wardrobe.**

Thrifting is not just a way to shop — it's a whole process. You're searching across multiple platforms, trying to picture how something fits with what you already own, figuring out if the price is actually good, and ultimately deciding whether it's worth it. That process involves a lot of searching, comparing, and reasoning that could be significantly more useful with the right tools.

In this project, you'll build FitFindr: a multi-tool AI agent that helps users find secondhand pieces and figure out how to wear them. The agent orchestrates a set of tools in response to a natural language request — searching listings, evaluating fit against an existing wardrobe, and generating a shareable outfit description — while handling the messy reality of what happens when a tool fails or returns nothing useful.

## Demo Video

🎥 Watch the demo: https://www.loom.com/share/6d272c63109e4387ba3bc33053e8b004

---

## Project Structure

```
ai201-project2-fitfindr-starter/
├── data/
│   ├── listings.json          # 40 mock secondhand listings
│   └── wardrobe_schema.json   # Wardrobe format + example/empty wardrobes
├── utils/
│   └── data_loader.py         # Helpers for loading listings + wardrobe
├── tools.py                   # The 3 tools: search_listings, suggest_outfit, create_fit_card
├── agent.py                   # Planning loop (run_agent), query parsing, trace logging
├── app.py                     # Gradio web UI
├── tests/
│   └── test_tools.py          # pytest tests for each tool (incl. failure modes)
├── planning.md                # Design spec (tools, planning loop, architecture)
├── pytest.ini                 # Test config (pythonpath, testpaths)
├── requirements.txt           # Python dependencies
└── README.md
```

---

## Setup

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Add your Groq API key** to a `.env` file in the project root
   (get a free key at [console.groq.com](https://console.groq.com)):
   ```
   GROQ_API_KEY=your_key_here
   ```
   `suggest_outfit` and `create_fit_card` call the Groq LLM, so the key is required
   to run the full agent.

---

## Running FitFindr

**Web app (Gradio):**
```bash
python app.py
```
Then open the localhost URL shown in your terminal (usually http://localhost:7860).
Type a query, pick a wardrobe, and hit **Find it**.

**From the terminal (CLI demo):**
```bash
python agent.py
```
Runs a happy-path query and the no-results path, printing a step-by-step trace.

**Tests:**
```bash
pytest
```
LLM-dependent tests are skipped automatically if `GROQ_API_KEY` is not set.

**Trace logging:** every run prints each step (tool, arguments, output, state) to the
terminal so you can watch state flow through the agent. Silence it with:
```bash
FITFINDR_TRACE=0    # set as an env var before running
```

---

## How It Works

The agent runs a fixed three-tool pipeline — **search → suggest → fit card** — with a
single early-exit branch when no listings match.

```
User query  (+ wardrobe choice)        ── app.py / Gradio UI
    │
    ▼
Planning Loop  run_agent(query, wardrobe)  ── agent.py ──────────┐
    │   reads/writes the SESSION dict                            │
    │                                                            │
    ├─► search_listings(description, size, max_price)  ─ tools.py│
    │       │ results == []                                      │
    │       ├──► [ERROR] session["error"]="No listings found" ──►│ return early
    │       │ results = [item, ...]                              │
    │       ▼                                                    │
    │   session["selected_item"] = results[0]                    │
    │       │ selected_item                                      │
    ├─► suggest_outfit(selected_item, wardrobe)  ─ tools.py      │
    │       │   (empty wardrobe → general advice)                │
    │   session["outfit_suggestion"] = "..."                     │
    │       │ outfit_suggestion, selected_item                   │
    └─► create_fit_card(outfit_suggestion, selected_item) ─ tools.py
            │   (empty outfit → error string)                    │
        session["fit_card"] = "..."                              │
            │                                  error path ───────┘
            ▼
        Return session  ──► app.py maps fields to 3 UI panels
```

- **User → Planning Loop:** `query` + chosen `wardrobe` enter `run_agent`.
- **Planning Loop ↔ Session:** the loop reads/writes one `session` dict; every tool result is stored there and the next step reads from it (no tool calls another tool directly).
- **Error branch:** the only early exit is `search_listings` returning `[]` → set `session["error"]` and return immediately, skipping `suggest_outfit` and `create_fit_card`.
- **Tool-level safety:** `suggest_outfit` and `create_fit_card` handle their own degenerate inputs (empty wardrobe / empty outfit) without raising, so the loop needs no extra branches for them.
- **Loop → User:** both paths return the same `session` dict; `app.py` shows `error` in panel 1, or maps `selected_item` / `outfit_suggestion` / `fit_card` to the three panels.

### Planning Loop

The loop runs the tools in a set order and uses the `session` dict to decide whether to
continue or stop. The only conditional that changes the path is the empty-results check
after `search_listings`.

```
session = _new_session(query, wardrobe)

Step 1 — Parse the query.
    parsed = _parse_query(session["query"])  # extract description, size, max_price
    session["parsed"] = parsed
    # Parsing choice: deterministic regex (no extra LLM call) — fast and testable.
    #   max_price ← "under $30" / "below 40" / "less than 25" / "$30"
    #   size      ← "size M" / "sz L" / "size 8"
    #   description ← the query with those phrases stripped out.
    # description is always set (falls back to the raw query if nothing strips out).
    # size and max_price are None if the user didn't mention them.

Step 2 — Search.
    results = search_listings(parsed["description"], parsed["size"], parsed["max_price"])
    session["search_results"] = results

    BRANCH on results:
        IF results == []  (empty list):
            session["error"] = "No listings matched '<query>'. Try a higher max_price or dropping the size filter."
            RETURN session   ← early exit; suggest_outfit and create_fit_card never run,
                               so outfit_suggestion and fit_card stay None.
        ELSE:
            session["selected_item"] = results[0]   # top-ranked match
            proceed to Step 3.

Step 3 — Suggest an outfit.
    outfit = suggest_outfit(session["selected_item"], session["wardrobe"])
    session["outfit_suggestion"] = outfit
    # No branch here: suggest_outfit never returns empty (empty wardrobe → general
    # advice), so its output is always safe to pass forward.

Step 4 — Create the fit card.
    card = create_fit_card(session["outfit_suggestion"], session["selected_item"])
    session["fit_card"] = card
    # create_fit_card guards its own empty-input case and returns an error-message
    # string rather than raising, so the loop does not need to branch on it.

Step 5 — Done.
    RETURN session   # session["error"] is None on the happy path.
```

### State Management

All state lives in one `session` dict, created by `_new_session(query, wardrobe)` in
`agent.py`. Tools are stateless (plain args in, plain values out); the planning loop is
the only thing that reads/writes `session`, so every tool-to-tool hand-off goes through
the dict rather than between tools directly.

| Field | Set by | Passed into |
|-------|--------|-------------|
| `query` | caller input | Step 1 parse |
| `parsed` (description, size, max_price) | Step 1 parse | `search_listings(...)` |
| `search_results` | `search_listings` | empty-check + `results[0]` |
| `selected_item` | `results[0]` | `suggest_outfit`, `create_fit_card` |
| `wardrobe` | caller input | `suggest_outfit` |
| `outfit_suggestion` | `suggest_outfit` | `create_fit_card` |
| `fit_card` | `create_fit_card` | returned to caller |
| `error` | empty-results branch | caller checks first |

Each query gets a fresh session that lives for one `run_agent` call and is returned at
the end — no state is shared across interactions. `error` is the one flow-control field:
set on the empty-results branch (early return), `None` on the happy path.

### Error Handling

| Tool | Failure mode | Agent response |
|------|-------------|----------------|
| `search_listings` | No results match the query | Set `session["error"]` and return early; skip the other tools. |
| `suggest_outfit` | Wardrobe is empty | Fall back to general styling advice; continue to `create_fit_card`. |
| `create_fit_card` | Outfit input is missing or incomplete | Return a descriptive error-message string instead of raising. |

---

## Tool Reference

### Tool 1: `search_listings(description, size, max_price)`

**What it does:** Searches the listings dataset for items matching a text description,
with optional filters for size and price. Loads listings with `load_listings()`, filters
by `max_price` and `size` (if provided), scores each remaining listing by keyword overlap
with the description, drops anything that scores 0, and returns the rest sorted best-first.

**Input parameters:**
- `description` (str): keywords describing the item — its style, type, and notes
- `size` (str, optional): size to filter by; `None` skips size filtering (case-insensitive, e.g. "M" matches "S/M")
- `max_price` (float, optional): price ceiling, inclusive; `None` skips price filtering

**Returns:** A list of matching listing dicts, sorted by relevance score (highest first),
with zero-score listings removed. Returns an empty list if nothing matches. Each dict
contains: `id`, `title`, `description`, `category`, `style_tags`, `size`, `condition`,
`price`, `colors`, `brand`, `platform`.

**On failure / no match:** Returns an empty list — never raises. The agent tells the user
nothing matched and suggests loosening the filters (higher price, drop the size).

### Tool 2: `suggest_outfit(new_item, wardrobe)`

**What it does:** Takes a thrifted item and the user's wardrobe and asks the LLM to suggest
1–2 complete outfits that style the new item with pieces the user already owns.

**Input parameters:**
- `new_item` (dict): the listing the user is considering (a `search_listings` result — uses `title`, `price`, `platform`, `style_tags`, `colors`, `category`)
- `wardrobe` (dict): the user's wardrobe, with an `items` key holding wardrobe item dicts; may be empty. Wardrobe items use a different shape than listings — `name` (not `title`), plus `category`, `colors`, `style_tags`, `notes`, and no price/platform.

**Returns:** A non-empty string of outfit suggestions. If `wardrobe["items"]` has items, the
LLM names specific pieces to pair with the new item; if empty, it gives general styling advice.

**On failure / empty wardrobe:** An empty wardrobe falls back to general styling advice
rather than returning an empty string or raising. The result is passed on to `create_fit_card`.

### Tool 3: `create_fit_card(outfit, new_item)`

**What it does:** Turns an outfit suggestion and the thrifted item into a short, casual,
shareable caption. Uses a higher LLM temperature so captions vary between runs.

**Input parameters:**
- `outfit` (str): the outfit suggestion string from `suggest_outfit()`
- `new_item` (dict): the listing dict for the thrifted item (used to mention name, price, platform)

**Returns:** A 2–4 sentence Instagram/TikTok-style caption. It mentions the item name,
price, and platform naturally (once each), captures the outfit vibe in specific terms, and
reads casual rather than like a product description.

**On failure / empty input:** If `outfit` is empty or whitespace-only, it does NOT raise — it
returns a descriptive error string, e.g. `"Can't create a fit card — no outfit was provided.
Suggest an outfit first."` The agent surfaces that message instead of a broken caption.

---

## The Data

### Listings dataset

`data/listings.json` contains 40 mock secondhand listings across categories (tops, bottoms,
outerwear, shoes, accessories) and styles (vintage, y2k, grunge, cottagecore, streetwear,
and more). Each listing has: `id`, `title`, `description`, `category`, `style_tags`, `size`,
`condition`, `price`, `colors`, `brand`, `platform`.

```python
from utils.data_loader import load_listings
listings = load_listings()
```

### Wardrobe schema

`data/wardrobe_schema.json` defines the format the agent uses to represent a user's wardrobe:
- `schema` — field definitions for a wardrobe item
- `example_wardrobe` — a sample wardrobe with 10 items, for testing
- `empty_wardrobe` — a starting template for a new user

```python
from utils.data_loader import get_example_wardrobe, get_empty_wardrobe
wardrobe = get_example_wardrobe()
```

---

## Development Notes

### AI Tool Plan

**Milestone 3 — Individual tool implementations:** I used Claude to implement each tool,
prompting it with that tool's spec block from `planning.md` plus the function's docstring,
one tool at a time. I reviewed each generated function against my spec before running it and
verified it aligned with the documented inputs, return value, and failure mode.

**Milestone 4 — Planning loop and state management:** I created the agent diagram from the
Planning Loop + State Management descriptions, then used that diagram and the specs in
`planning.md` to prompt Claude to implement the planning loop. I reviewed the generated code
before running — asking Claude to explain parts of it — and checked that it branches on the
`search_listings` result, stores values in the `session` dict, and does not call all three
tools unconditionally.

### A Complete Interaction (Step by Step)

**Example query:** *"I'm looking for a vintage graphic tee under $30, size M. I mostly wear
baggy jeans and chunky sneakers."*

**Step 1 — `search_listings`** (find matching listings)
```text
Input:   description = "I'm looking for a vintage graphic tee. I mostly wear baggy jeans and chunky sneakers"
         size = "M"
         max_price = 30.0
Output:  8 results — top: Y2K Baby Tee — Butterfly Print (lst_002)
State:   session['selected_item'] = lst_002
```

**Step 2 — `suggest_outfit`** (style it with the user's wardrobe)
```text
Input:   item = "Y2K Baby Tee — Butterfly Print"
         wardrobe = 10 items
Output:  "The Y2K Baby Tee is a cute addition to your wardrobe. Here are two ..." (564 chars)
State:   session['outfit_suggestion'] set
```

**Step 3 — `create_fit_card`** (write a shareable caption)
```text
Input:   outfit = 564-character outfit suggestion
         item = "Y2K Baby Tee — Butterfly Print"
Output:  "I'm obsessed with my new Y2K Baby Tee, especially since I scored it..." (467 chars)
State:   session['fit_card'] set
```

**Final output to user:**

<img src="image.png" alt="FitFindr output — listing, outfit, and fit card panels" width="600">
