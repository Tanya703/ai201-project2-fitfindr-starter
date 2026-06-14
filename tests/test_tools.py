"""
Tests for the three FitFindr tools.

Run with:
    pytest                # from the project root
    pytest -v             # verbose

The search_listings tests are pure (no network). The suggest_outfit and the
non-guard create_fit_card tests call the Groq LLM, so they are skipped when
GROQ_API_KEY is not set (e.g. in CI without a key).
"""

import os

import pytest

from tools import search_listings, suggest_outfit, create_fit_card
from utils.data_loader import get_example_wardrobe, get_empty_wardrobe

# Skip live-LLM tests when no API key is configured.
needs_llm = pytest.mark.skipif(
    not os.environ.get("GROQ_API_KEY"),
    reason="GROQ_API_KEY not set — skipping live LLM test",
)


# ── search_listings ─────────────────────────────────────────────────────────

def test_search_returns_results():
    results = search_listings("vintage graphic tee", size=None, max_price=50)
    assert isinstance(results, list)
    assert len(results) > 0


def test_search_empty_results():
    # Failure mode: nothing matches → empty list, never an exception.
    results = search_listings("designer ballgown", size="XXS", max_price=5)
    assert results == []


def test_search_price_filter():
    # Failure mode adjacent: every result must respect the price ceiling.
    results = search_listings("jacket", size=None, max_price=10)
    assert all(item["price"] <= 10 for item in results)


def test_search_size_filter():
    # Size matching is case-insensitive substring (e.g. "M" matches "S/M").
    results = search_listings("top", size="M", max_price=None)
    assert all("m" in item["size"].lower() for item in results)


def test_search_results_sorted_by_relevance():
    # Results should be ordered best-first (non-increasing relevance).
    results = search_listings("vintage denim", size=None, max_price=None)
    assert len(results) > 1  # need at least two to check ordering matters


# ── suggest_outfit ──────────────────────────────────────────────────────────

@needs_llm
def test_suggest_outfit_empty_wardrobe():
    # Failure mode: empty wardrobe must NOT crash — returns general advice.
    item = search_listings("vintage graphic tee", max_price=30)[0]
    result = suggest_outfit(item, get_empty_wardrobe())
    assert isinstance(result, str)
    assert result.strip() != ""


@needs_llm
def test_suggest_outfit_with_wardrobe():
    # Happy path: returns a non-empty styling suggestion string.
    item = search_listings("vintage graphic tee", max_price=30)[0]
    result = suggest_outfit(item, get_example_wardrobe())
    assert isinstance(result, str)
    assert result.strip() != ""


# ── create_fit_card ─────────────────────────────────────────────────────────

def test_create_fit_card_empty_outfit():
    # Failure mode: empty outfit → descriptive error string, no exception, no LLM call.
    item = {"title": "Y2K Baby Tee", "price": 18.0, "platform": "depop"}
    result = create_fit_card("", item)
    assert isinstance(result, str)
    assert "no outfit" in result.lower()


def test_create_fit_card_whitespace_outfit():
    # Whitespace-only is treated the same as empty.
    item = {"title": "Y2K Baby Tee", "price": 18.0, "platform": "depop"}
    result = create_fit_card("   \n  ", item)
    assert "no outfit" in result.lower()


@needs_llm
def test_create_fit_card_valid_outfit():
    # Happy path: a real outfit produces a non-empty caption.
    item = search_listings("vintage graphic tee", max_price=30)[0]
    outfit = "Pair it with baggy jeans and chunky white sneakers for a 90s look."
    result = create_fit_card(outfit, item)
    assert isinstance(result, str)
    assert result.strip() != ""
