"""
agent.py

The FitFindr planning loop. Orchestrates the three tools in response to a
natural language user query, passing state between them via a session dict.

Complete tools.py and test each tool in isolation before implementing this file.

Usage (once implemented):
    from agent import run_agent
    from utils.data_loader import get_example_wardrobe

    result = run_agent(
        query="vintage graphic tee under $30, size M",
        wardrobe=get_example_wardrobe(),
    )
    print(result["fit_card"])
    print(result["error"])   # None on success
"""

import os
import re
import sys

from tools import search_listings, suggest_outfit, create_fit_card

# Windows terminals default to cp1252, which can't print box-drawing chars,
# arrows, or em-dashes (common in LLM output). Switch stdout/stderr to UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")


# ── trace logging ───────────────────────────────────────────────────────────
# Prints each planning-loop step (tool, arguments, output, state) to the
# terminal so you can watch state flow while the app runs. Set the env var
# FITFINDR_TRACE=0 to silence it.

_TRACE = os.environ.get("FITFINDR_TRACE", "1") != "0"


def _trace(label: str, message: str = "") -> None:
    """Print one trace line if tracing is enabled."""
    if _TRACE:
        print(f"  {label:<9} {message}".rstrip())


def _short(text: str, limit: int = 70) -> str:
    """Collapse whitespace and truncate a string for one-line trace output."""
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


# ── session state ─────────────────────────────────────────────────────────────

def _new_session(query: str, wardrobe: dict) -> dict:
    """
    Initialize and return a fresh session dict for one user interaction.

    The session dict is the single source of truth for everything that happens
    during a run — it stores the original query, parsed parameters, tool results,
    and any error that caused early termination.

    You may add fields to this dict as needed for your implementation.
    """
    return {
        "query": query,              # original user query
        "parsed": {},                # extracted description / size / max_price
        "search_results": [],        # list of matching listing dicts
        "selected_item": None,       # top result, passed into suggest_outfit
        "wardrobe": wardrobe,        # user's wardrobe dict
        "outfit_suggestion": None,   # string returned by suggest_outfit
        "fit_card": None,            # string returned by create_fit_card
        "error": None,               # set if the interaction ended early
    }


# ── planning loop ─────────────────────────────────────────────────────────────

def run_agent(query: str, wardrobe: dict) -> dict:
    """
    Main agent entry point. Runs the FitFindr planning loop for a single
    user interaction and returns the completed session dict.

    Args:
        query:    Natural language user request
                  (e.g., "vintage graphic tee under $30, size M")
        wardrobe: User's wardrobe dict — use get_example_wardrobe() or
                  get_empty_wardrobe() from utils/data_loader.py

    Returns:
        The session dict after the interaction completes. Check session["error"]
        first — if it is not None, the interaction ended early and the other
        output fields (outfit_suggestion, fit_card) will be None.

    TODO — implement this function using the planning loop you designed in planning.md:

        Step 1: Initialize the session with _new_session().

        Step 2: Parse the user's query to extract a description, size, and
                max_price. You can use regex, string splitting, or ask the LLM
                to parse it — document your choice in planning.md.
                Store the result in session["parsed"].

        Step 3: Call search_listings() with the parsed parameters.
                Store results in session["search_results"].
                If no results: set session["error"] to a helpful message and
                return the session early. Do NOT proceed to suggest_outfit
                with empty input.

        Step 4: Select the item to use (e.g., the top result).
                Store it in session["selected_item"].

        Step 5: Call suggest_outfit() with the selected item and wardrobe.
                Store the result in session["outfit_suggestion"].

        Step 6: Call create_fit_card() with the outfit suggestion and selected item.
                Store the result in session["fit_card"].

        Step 7: Return the session.

    Before writing code, complete the Planning Loop and State Management sections
    of planning.md — your implementation should match what you described there.
    """
    # Step 1 — Initialize the session (single source of truth for this run).
    session = _new_session(query, wardrobe)
    _trace("[AGENT]", "─" * 60)
    _trace("[AGENT]", f"new session  query={query!r}")
    _trace("[AGENT]", f"wardrobe = {len(wardrobe.get('items', []))} items")

    # Step 2 — Parse the query into description / size / max_price.
    session["parsed"] = _parse_query(query)
    p = session["parsed"]
    _trace("[STEP 1]", f"_parse_query → description={p['description']!r}, "
                       f"size={p['size']!r}, max_price={p['max_price']!r}")

    # Step 3 — Search. Branch on the result: empty → set error and return early.
    _trace("[STEP 2]", f"search_listings(description={p['description']!r}, "
                       f"size={p['size']!r}, max_price={p['max_price']!r})")
    results = search_listings(p["description"], p["size"], p["max_price"])
    session["search_results"] = results
    _trace("[OUTPUT]", f"→ {len(results)} result(s)"
           + (f" | top: {results[0]['title']!r} ({results[0]['id']})" if results else ""))

    if not results:
        session["error"] = (
            f"No listings matched '{query}'. "
            "Try a higher max price or dropping the size filter."
        )
        _trace("[BRANCH]", "empty results → set session['error'], return early "
                           "(suggest_outfit + create_fit_card skipped)")
        _trace("[AGENT]", f"done  error={session['error']!r}")
        _trace("[AGENT]", "─" * 60)
        return session  # do NOT proceed to suggest_outfit with empty input

    # Step 4 — Select the top-ranked match.
    session["selected_item"] = results[0]
    _trace("[STATE]", f"session['selected_item'] = {results[0]['id']} "
                      f"({results[0]['title']!r})")

    # Step 5 — Suggest an outfit (handles an empty wardrobe internally).
    _trace("[STEP 3]", f"suggest_outfit(item={session['selected_item']['title']!r}, "
                       f"wardrobe={len(session['wardrobe'].get('items', []))} items)")
    session["outfit_suggestion"] = suggest_outfit(
        session["selected_item"], session["wardrobe"]
    )
    _trace("[OUTPUT]", f"→ {_short(session['outfit_suggestion'])} "
                       f"({len(session['outfit_suggestion'])} chars)")
    _trace("[STATE]", "session['outfit_suggestion'] set "
                      "→ feeds create_fit_card next")

    # Step 6 — Turn the outfit into a shareable fit card.
    _trace("[STEP 4]", f"create_fit_card(outfit={len(session['outfit_suggestion'])} chars, "
                       f"item={session['selected_item']['title']!r})")
    session["fit_card"] = create_fit_card(
        session["outfit_suggestion"], session["selected_item"]
    )
    _trace("[OUTPUT]", f"→ {_short(session['fit_card'])} "
                       f"({len(session['fit_card'])} chars)")
    _trace("[STATE]", "session['fit_card'] set")

    # Step 7 — Return the completed session (error stays None on the happy path).
    _trace("[AGENT]", f"done  error={session['error']!r}")
    _trace("[AGENT]", "─" * 60)
    return session


# ── query parsing ─────────────────────────────────────────────────────────────

def _parse_query(query: str) -> dict:
    """
    Extract a description, optional size, and optional max_price from a natural
    language query using simple regex rules (no LLM call — fast and testable).

    Examples:
        "vintage graphic tee under $30, size M"
            → {"description": "vintage graphic tee", "size": "M", "max_price": 30.0}
        "black combat boots size 8"
            → {"description": "black combat boots", "size": "8", "max_price": None}

    `description` is always set — if nothing else can be stripped out, it falls
    back to the raw query. `size` and `max_price` are None when not mentioned.
    """
    description = query
    size = None
    max_price = None

    # max_price: "under $30", "below 40", "less than 25", "max $50", "$30".
    price_match = re.search(
        r"(?:under|below|less than|max|up to|<)\s*\$?\s*(\d+(?:\.\d+)?)",
        description,
        flags=re.IGNORECASE,
    )
    if price_match is None:
        price_match = re.search(r"\$\s*(\d+(?:\.\d+)?)", description)
    if price_match:
        max_price = float(price_match.group(1))
        description = description.replace(price_match.group(0), " ")

    # size: "size M", "size 8", "sz L".
    size_match = re.search(
        r"\b(?:size|sz)\s+([A-Za-z0-9/]+)", description, flags=re.IGNORECASE
    )
    if size_match:
        size = size_match.group(1).upper()
        description = description.replace(size_match.group(0), " ")

    # Clean up leftover punctuation/whitespace; fall back to the raw query.
    description = re.sub(r"\s+", " ", description).strip(" ,.-")
    if not description:
        description = query

    return {"description": description, "size": size, "max_price": max_price}


# ── CLI test ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from utils.data_loader import get_example_wardrobe, get_empty_wardrobe

    print("=== Happy path: graphic tee ===\n")
    session = run_agent(
        query="looking for a vintage graphic tee under $30",
        wardrobe=get_example_wardrobe(),
    )
    if session["error"]:
        print(f"Error: {session['error']}")
    else:
        print(f"Found: {session['selected_item']['title']}")
        print(f"\nOutfit: {session['outfit_suggestion']}")
        print(f"\nFit card: {session['fit_card']}")

    print("\n\n=== No-results path ===\n")
    session2 = run_agent(
        query="designer ballgown size XXS under $5",
        wardrobe=get_example_wardrobe(),
    )
    print(f"Error message: {session2['error']}")
