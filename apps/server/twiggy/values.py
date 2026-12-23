from enum import StrEnum


class City(StrEnum):
    BENGALURU = "Bengaluru"
    MUMBAI = "Mumbai"
    DELHI = "Delhi"
    HYDERABAD = "Hyderabad"
    CHENNAI = "Chennai"
    PUNE = "Pune"


CITY_CENTERS = {
    City.BENGALURU: (12.9716, 77.5946),
    City.MUMBAI: (19.0760, 72.8777),
    City.DELHI: (28.6139, 77.2090),
    City.HYDERABAD: (17.3850, 78.4867),
    City.CHENNAI: (13.0827, 80.2707),
    City.PUNE: (18.5204, 73.8567),
}


class Diet(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


class Allergen(StrEnum):
    DAIRY = "dairy"
    GLUTEN = "gluten"
    SOY = "soy"
    PEANUT = "peanut"
    TREE_NUT = "tree_nut"
    EGG = "egg"
    SHELLFISH = "shellfish"


class VegType(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class Cuisine(StrEnum):
    SOUTH_INDIAN = "South Indian"
    CHINESE = "Chinese"
    STREET_FOOD = "Street Food"
    HEALTHY = "Healthy"
    NORTH_INDIAN = "North Indian"
    SEAFOOD = "Seafood"
    BIRYANI = "Biryani"
    DESSERTS = "Desserts"


class CoordinateSource(StrEnum):
    USER_SUPPLIED = "user_supplied"
    DEMO_CITY_CENTER = "demo_city_center"


MAX_LINE_QUANTITY = 50
MAX_CART_QUANTITY = 100
HIGH_VALUE_PAISE = 200_000
MAX_RUPEES = 1_000_000_000
PAISE_PER_RUPEE = 100
SEED_VERSION = "twiggy_genie_v1"
RESTAURANT_COUNT = 120
DISH_COUNT = 3000
