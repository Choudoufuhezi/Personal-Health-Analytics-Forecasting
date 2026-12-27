"""Conservative food identity and preparation checks shared by both lookup paths."""

import re
from dataclasses import dataclass

import httpx

from app.meal_providers import search
from app.vision.schemas import FoodSuggestion

ALIASES = {
    "wood ear": ("black fungus", "wood ear", "wood ears", "cloud ear", "tree ear", "mu er", "木耳"),
    "tofu skin": ("bean curd skin", "tofu skin", "yuba", "fuzhu", "腐竹"),
    "enoki": ("enoki", "enokitake", "golden needle mushroom", "金针菇"),
    "napa cabbage": ("napa cabbage", "chinese cabbage", "pe tsai", "大白菜"),
}
STATES = {
    "dried": {"dry", "dried", "dehydrated", "uncooked", "powder"},
    "raw": {"raw"},
    "cooked": {"cooked", "boiled", "steamed", "roasted", "grilled", "fried", "baked", "braised"},
}
MODIFIERS = {
    "with",
    "and",
    "without",
    "fresh",
    "sliced",
    "chopped",
    "piece",
    "in",
    "of",
    "plain",
    "shredded",
    "hydrated",
    "rehydrated",
    "unspecified",
    "unknown",
}
MODIFIERS.update(*STATES.values())


def normalize(text: str) -> str:
    value = " ".join(re.findall(r"[^\W_]+", text.casefold()))
    value = value.replace("cabbage chinese", "chinese cabbage")
    for canonical, variants in ALIASES.items():
        for variant in variants:
            value = re.sub(r"\b" + re.escape(variant) + r"\b", canonical, value)
    return (
        value.replace("enoki mushrooms", "enoki")
        .replace("enoki mushroom", "enoki")
        .replace("wood ear mushrooms", "wood ear")
        .replace("wood ear mushroom", "wood ear")
    )


def words(text: str) -> set[str]:
    return {
        word.removesuffix("s") if word.endswith("s") and not word.endswith(("ss", "us")) else word
        for word in normalize(text).split()
    }


def identity(text: str) -> set[str]:
    return words(text) - MODIFIERS


def compatible(term: str, name: str, *, automatic: bool = True) -> bool:
    """Require the food itself, not just a shared colour, cut or cooking method."""
    needed = identity(term)
    if not needed or not needed <= identity(name):
        return False
    requested, found = words(term), words(name)
    for state, tokens in STATES.items():
        if requested & tokens and any(
            found & other for key, other in STATES.items() if key != state
        ):
            return False
    if found & STATES["dried"] and not requested & STATES["dried"]:
        return False
    if automatic:
        if any(requested & tokens and not found & tokens for tokens in STATES.values()):
            return False
        # Prevent a component being replaced with a prepared dish, or vice versa.
        for marker in (
            "soup",
            "broth",
            "sauce",
            "mix",
            "fried",
            "ice",
            "oil",
            "juice",
            "breaded",
            "canned",
        ):
            if (marker in requested) != (marker in found):
                return False
    return True


@dataclass(frozen=True)
class Lookup:
    term: str
    preparation: str
    queries: tuple[str, ...]

    @classmethod
    def from_food(cls, food: FoodSuggestion) -> "Lookup":
        detail = food.detail
        name = normalize(food.food)
        canonical = normalize(detail.canonical_name) if detail else name
        prep = normalize(detail.preparation) if detail else ""
        # A model-supplied synonym must not silently change the food.
        if identity(name) != identity(canonical):
            canonical = name
        states = sorted(words(name + " " + prep) & set[str]().union(*STATES.values()))
        term = " ".join(dict.fromkeys(canonical.split() + states))
        options = [term]
        if detail:
            options.extend(normalize(q) for q in detail.search_terms if len(q) <= 120)
        options.append(canonical)
        queries = tuple(
            dict.fromkeys(
                q for q in options if q and len(q) <= 120 and identity(canonical) <= identity(q)
            )
        )
        return cls(term, prep, queries[:2])

    def candidates(self, client: httpx.Client, *, automatic: bool = True) -> dict[int, str]:
        for query in self.queries:
            results = {
                i: name
                for i, name in search(client, query)
                if 0 < i < 2**63
                and len(name) <= 200
                and compatible(self.term, name, automatic=automatic)
            }
            if results:
                return results
        return {}
