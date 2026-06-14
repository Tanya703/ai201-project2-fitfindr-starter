# FitFindr — planning.md

> Complete this document before writing any implementation code.
> Your spec and agent diagram are what you'll use to direct AI tools (Claude, Copilot, etc.) to generate your implementation — the more specific they are, the more useful the generated code will be.
> Your planning.md will be reviewed as part of your submission.
> Update it before starting any stretch features.

---

## Tools

List every tool your agent will use. For each tool, fill in all four fields.
You must have at least 3 tools. The three required tools are listed — add any additional tools below them.

### Tool 1: search_listings

**What it does:**
<!-- Describe what this tool does in 1–2 sentences -->
Searches the listings dataset for items matching a text description, with optional filters for size and price. Loads listings with load_listings(), filters by max_price and size (if provided), scores each remaining listing by keyword overlap with the description, drops anything that scores 0, and returns the rest sorted best-first.


**Input parameters:**
<!-- List each parameter, its type, and what it represents -->
- `description` (str): keywords describing the item — its style, type, and notes
- `size` (str, optional): size to filter by; None skips size filtering (matching is case-insensitive, e.g. "M" matches "S/M")
- `max_price` (float, optional): price ceiling, inclusive; None skips price filtering


**What it returns:**
<!-- Describe the return value — what fields does a result contain? -->
A list of matching listing dicts, sorted by relevance score (highest first), with zero-score listings removed. Returns an empty list if nothing matches. Each dict contains: id, title, description, category, style_tags, size, condition, price, colors, brand, and platform.

**What happens if it fails or returns nothing:**
<!-- What should the agent do if no listings match? -->
Returns an empty list — it never raises an exception. The agent should tell the user nothing matched and suggest loosening the filters (higher price, drop the size).

---

### Tool 2: suggest_outfit

**What it does:**
<!-- Describe what this tool does in 1–2 sentences -->
Takes a thrifted item and the user's existing wardrobe and asks the LLM to suggest 1–2 complete outfits that style the new item with pieces the user already owns.

**Input parameters:**
<!-- List each parameter, its type, and what it represents -->
- `new_item` (dict): the listing the user is considering buying (a search_listings result — uses `title`, `price`, `platform`, `style_tags`, `colors`, `category`, etc.)
- `wardrobe` (dict): the user's wardrobe, with an `items` key holding a list of wardrobe item dicts; may be empty. Note wardrobe items use a different shape than listings — `name` (not `title`), plus `category`, `colors`, `style_tags`, `notes`, and no price/platform.

**What it returns:**
<!-- Describe the return value -->
A non-empty string of outfit suggestions in natural language. If `wardrobe['items']` has items, the LLM names specific pieces to pair with the new item; if empty, the LLM gives general styling advice for the item instead.

**What happens if it fails or returns nothing:**
<!-- What should the agent do if the wardrobe is empty or no outfit can be suggested? -->
An empty wardrobe  falls back to general styling advice rather than returning an empty string or raising. The agent passes whatever string comes back on to create_fit_card.

---

### Tool 3: create_fit_card

**What it does:**
<!-- Describe what this tool does in 1–2 sentences -->
Turns an outfit suggestion and the thrifted item into a short, casual, shareable caption for the find. Uses a higher LLM temperature so captions sound different each time for different inputs.

**Input parameters:**
<!-- List each parameter, its type, and what it represents -->
- `outfit` (str): the outfit suggestion string produced by suggest_outfit()
- `new_item` (dict): the listing dict for the thrifted item (used to mention name, price, and platform)

**What it returns:**
<!-- Describe the return value -->
A 2–4 sentence string usable as an Instagram/TikTok caption. It mentions the item name, price, and platform naturally (once each), captures the outfit vibe in specific terms, and reads casual rather than like a product description.

**What happens if it fails or returns nothing:**
<!-- What should the agent do if the outfit data is incomplete? -->
If `outfit` is empty or whitespace-only, it does NOT raise — it returns a descriptive error message string, e.g. `"Can't create a fit card — no outfit was provided. Suggest an outfit first."` The agent surfaces that message to the user instead of showing a broken caption.

---

### Additional Tools (if any)

<!-- Copy the block above for any tools beyond the required three -->

---

## Planning Loop

**How does your agent decide which tool to call next?**
<!-- Describe the logic your planning loop uses. What does it look at? What conditions change its behavior? How does it know when it's done? -->

The loop is a fixed pipeline (search → suggest → card) with one early-exit branch.It runs the tools in a set order and uses the `session` dict to decide whether to continue or stop. The only conditional that changes the path is the empty-results
check after `search_listings`.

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

---

## State Management

**How does information from one tool get passed to the next?**
<!-- Describe how your agent stores and accesses state within a session. What data is tracked? How is it passed between tool calls? -->

All state lives in one `session` dict, created by `_new_session(query, wardrobe)` in `agent.py`. Tools are stateless (plain args in, plain values out); the planning loop is the only thing that reads/writes `session`, so every tool-to-tool hand-off
goes through the dict rather than between tools directly.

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

Each query gets a fresh session that lives for one `run_agent` call and is returned at the end — no state is shared across interactions. `error` is the one flow-control field: set on the empty-results branch (early return), `None` on the happy path.

---

## Error Handling

For each tool, describe the specific failure mode you're handling and what the agent does in response.

| Tool | Failure mode | Agent response |
|------|-------------|----------------|
| search_listings | No results match the query | Set `session["error"]` and return early; skip the other tools. |
| suggest_outfit | Wardrobe is empty | Fall back to general styling advice; continue to create_fit_card. |
| create_fit_card | Outfit input is missing or incomplete | Return a descriptive error-message string instead of raising. |

---

## Architecture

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
- **Loop → User:** both paths return the same `session` dict; `app.py` shows `error` in panel 1 or maps `selected_item` / `outfit_suggestion` / `fit_card` to the three panels.

---

## AI Tool Plan

<!-- For each part of the implementation below, describe:
     - Which AI tool you plan to use (Claude, Copilot, ChatGPT, etc.)
     - What you'll give it as input (which sections of this planning.md, your agent diagram)
     - What you expect it to produce
     - How you'll verify the output matches your spec before moving on

     "I'll use AI to help me code" is not a plan.
     "I'll give Claude my Tool 1 spec (inputs, return value, failure mode) and ask it to implement
     search_listings() using load_listings() from the data loader — then test it against 3 queries
     before trusting it" is a plan. -->

**Milestone 3 — Individual tool implementations:**

I used Calude AI to implement each tool. I used  planning.md tool specs to prompt an AI tool to implement each function. I prompted one tool at a time — paste in that tool's spec block, added the docstring for that function and ask it to implement that function in tools.py. Review each generated function against your spec before running it and varified if it aligned with my specs.
**Milestone 4 — Planning loop and state management:**

I created the agent diagram by passing the description of the Planning Loop + State Management. Then I used that diagram and specs from planning.md to prompt an AI tool to help you implement the planning loop. When I received generated code, I reviewed it before running. Asked Claude to explain some parts of code. I checked if it branches on the search_listings result, stores values in the session dict and doesn't call all three tools unconditionally.
---

## A Complete Interaction (Step by Step)

Write out what a full user interaction looks like from start to finish — tool call by tool call. Use a specific example query.

**Example user query:** "I'm looking for a vintage graphic tee under $30, size M. I mostly wear baggy jeans and chunky sneakers."

### Step 1:

The agent searches for matching listings based on the user's request.

**Tool Called:** `search_listings`

**Input:**

```text
description = "I'm looking for a vintage graphic tee. I mostly wear baggy jeans and chunky sneakers"
size = "M"
max_price = 30.0
```

**Output:**

```text
8 result(s)

Top result:
Y2K Baby Tee — Butterfly Print (lst_002)
```

**State Update:**

```text
session['selected_item'] = lst_002
```

---

### Step 2:

The agent generates outfit recommendations using the selected item and the user's wardrobe.

**Tool Called:** `suggest_outfit`

**Input:**

```text
item = "Y2K Baby Tee — Butterfly Print"
wardrobe = 10 items
```

**Output:**

```text
"The Y2K Baby Tee is a cute addition to your wardrobe. Here are two ..."
(564 characters)
```

**State Update:**

```text
session['outfit_suggestion'] set
```

---

### Step 3:

The agent creates a fit card from the generated outfit recommendation.

**Tool Called:** `create_fit_card`

**Input:**

```text
outfit = 564 character outfit suggestion
item = "Y2K Baby Tee — Butterfly Print"
```

**Output:**

```text
"I'm obsessed with my new Y2K Baby Tee, especially since I scored it..."
(467 characters)
```

**State Update:**

```text
session['fit_card'] set
```

---

## Final Output to User

The user receives:

<img src="image.png" alt="Output" width="600">
