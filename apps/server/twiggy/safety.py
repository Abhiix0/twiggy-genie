from collections.abc import Iterable
from typing import Any

from twiggy.values import Allergen, Diet, VegType

DIET_ORDER = {Diet.JAIN: 0, Diet.VEG: 1, Diet.EGGETARIAN: 2, Diet.NONVEG: 3}
ALLERGEN_ALIASES = {
    "milk": Allergen.DAIRY,
    "peanuts": Allergen.PEANUT,
    "tree nuts": Allergen.TREE_NUT,
    "tree_nuts": Allergen.TREE_NUT,
    "tree nut": Allergen.TREE_NUT,
    "tree-nut": Allergen.TREE_NUT,
    "tree-nuts": Allergen.TREE_NUT,
    "soybeans": Allergen.SOY,
    "soya": Allergen.SOY,
    "eggs": Allergen.EGG,
}


def normalize_allergens(value: Any) -> list[Allergen]:
    if not isinstance(value, list | tuple) or len(value) > 16:
        raise ValueError("Supply at most 16 listed allergen labels as an array")
    allergens = set()
    for item in value:
        if not isinstance(item, str) or len(item) > 40:
            raise ValueError("Invalid allergen label")
        label = item.strip().casefold()
        try:
            allergens.add(ALLERGEN_ALIASES[label] if label in ALLERGEN_ALIASES else Allergen(label))
        except ValueError:
            raise ValueError("Unknown or ambiguous allergen label") from None
    return sorted(allergens)


def strictest_diet(*diets: Diet | None) -> Diet | None:
    return min(
        (diet for diet in diets if diet is not None), key=DIET_ORDER.__getitem__, default=None
    )


def diet_allows(diet: Diet | None, veg_type: str, jain_friendly: bool) -> bool:
    if veg_type not in {VegType.VEG, VegType.EGG, VegType.NONVEG}:
        return False
    if diet == Diet.JAIN:
        return veg_type == VegType.VEG and jain_friendly
    if diet == Diet.VEG:
        return veg_type == VegType.VEG
    if diet == Diet.EGGETARIAN:
        return veg_type in {VegType.VEG, VegType.EGG}
    return True


def allergen_conflict(listed: Iterable[str], excluded: Iterable[str]) -> bool:
    known = set(Allergen)
    present = set(listed)
    return not present <= known or not present.isdisjoint(excluded)
