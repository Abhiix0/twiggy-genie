from datetime import time
from itertools import product

import pytest

from twiggy.catalogue.eta import distance_km, travel_minutes, within_open_hours
from twiggy.safety import allergen_conflict, diet_allows, normalize_allergens, strictest_diet
from twiggy.values import Allergen, Diet, VegType

DISH_KINDS = [
    (VegType.VEG, True),
    (VegType.VEG, False),
    (VegType.EGG, False),
    (VegType.NONVEG, False),
]
EXPECTED = {
    Diet.VEG: (True, True, False, False),
    Diet.JAIN: (True, False, False, False),
    Diet.EGGETARIAN: (True, True, True, False),
    Diet.NONVEG: (True, True, True, True),
}


@pytest.mark.parametrize(("diet", "kind"), list(product(Diet, range(4))))
def test_diet_matrix(diet: Diet, kind: int) -> None:
    assert diet_allows(diet, *DISH_KINDS[kind]) is EXPECTED[diet][kind]


@pytest.mark.parametrize("allergen", list(Allergen))
def test_canonical_allergen_intersection(allergen: Allergen) -> None:
    assert allergen_conflict([allergen], [allergen])
    assert not allergen_conflict([], [allergen])


def test_aliases_and_intersections_fail_closed() -> None:
    assert normalize_allergens([" Peanuts ", "milk", "EGGS", "tree nuts", "peanut"]) == [
        "dairy",
        "egg",
        "peanut",
        "tree_nut",
    ]
    for label in ("nuts", "unknown"):
        with pytest.raises(ValueError, match="Unknown or ambiguous"):
            normalize_allergens([label])
    assert allergen_conflict(["unclassifiable"], [])
    assert not diet_allows(Diet.NONVEG, "unclassifiable", False)
    assert strictest_diet(Diet.VEG, Diet.EGGETARIAN, Diet.JAIN) == Diet.JAIN


def test_distance_ceiling_and_overnight_intervals() -> None:
    assert distance_km(0, 0, 0, 0) == 0
    assert distance_km(0, 0, 0, 1) == pytest.approx(111.1949266)
    assert travel_minutes(6.0) == 18
    assert travel_minutes(6.001) == 19
    assert travel_minutes(distance_km(0, 0, 0, 1)) == 334
    assert within_open_hours("18:00-02:00", time(18))
    assert within_open_hours("18:00-02:00", time(1, 59))
    assert not within_open_hours("18:00-02:00", time(2))
    assert not within_open_hours("18:00-02:00", time(12))
    assert within_open_hours("10:00-23:00", time(20))
    assert not within_open_hours("10:00-23:00", time(23))
