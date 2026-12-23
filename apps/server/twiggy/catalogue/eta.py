from datetime import time
from math import asin, ceil, cos, radians, sin, sqrt


def distance_km(lat: float, lng: float, other_lat: float, other_lng: float) -> float:
    first, second = radians(lat), radians(other_lat)
    angular = sin((second - first) / 2) ** 2 + (
        cos(first) * cos(second) * sin(radians(other_lng - lng) / 2) ** 2
    )
    return 2 * 6371 * asin(sqrt(min(1, max(0, angular))))


def travel_minutes(distance: float) -> int:
    return ceil(distance / 20 * 60)


def within_open_hours(hours: str, local_time: time) -> bool:
    start, end = (time.fromisoformat(value) for value in hours.split("-", maxsplit=1))
    if start <= end:
        return start <= local_time < end
    return local_time >= start or local_time < end
