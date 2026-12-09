"""Find restaurants near a US ZIP code during setup."""

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt

from aiohttp import ClientError, ClientTimeout

from .const import BASE_URL
from .source import normalize_location

SEARCH_MILES = 15
METERS_PER_MILE = 1609.344
SEARCH_RADIUS = round(SEARCH_MILES * METERS_PER_MILE)
ZIP_URL = "https://api.zippopotam.us/us"


class RestaurantLookupError(Exception):
    """A ZIP or restaurant lookup failed with a translatable error."""


@dataclass(frozen=True)
class Restaurant:
    """A restaurant choice from Culver's locator."""

    slug: str
    name: str
    street: str
    miles: float

    @property
    def label(self):
        address = f" · {self.street}" if self.street else ""
        return f"{self.name}{address} · {self.miles:.1f} mi"


def _coordinates(latitude, longitude):
    latitude, longitude = float(latitude), float(longitude)
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Invalid coordinates")
    return latitude, longitude


def _miles(origin, destination):
    lat1, lon1 = map(radians, origin)
    lat2, lon2 = map(radians, destination)
    haversine = sin((lat2 - lat1) / 2) ** 2
    haversine += cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 / METERS_PER_MILE * asin(sqrt(min(1, haversine)))


def _restaurant_slug(record, metadata):
    # A restaurant page URL is the clearest identifier. Never use the
    # flavorOfDaySlug, which points at a custard image.
    fields = {key.lower(): value for source in (record, metadata) for key, value in source.items()}
    urls = [
        value for value in fields.values()
        if isinstance(value, str) and "/restaurants/" in value
    ]
    aliases = (
        "restaurantslug", "locationslug", "storeslug", "webslug", "urlslug", "seoslug",
        "restauranturl", "locationurl", "storeurl", "restaurantpath", "weburl", "slug",
    )
    for value in (*urls, *(fields.get(key) for key in aliases)):
        if not isinstance(value, str):
            continue
        if value.startswith("/restaurants/"):
            value = BASE_URL + value
        try:
            slug = normalize_location(value)
        except ValueError:
            continue
        if not slug.isdecimal():
            return slug
    return None


def parse_locations(payload, origin):
    """Filter, deduplicate, and sort the locator's nearby restaurant records."""
    if payload.get("isSuccessful") is False:
        raise ValueError("Locator returned an error")
    data = payload["data"]
    records = data.get("geofences")
    if records is None and data.get("totalResults") == 0:
        return []
    if not isinstance(records, list):
        raise ValueError("Locator did not return a list of restaurants")

    restaurants = {}
    nearby = False
    for record in records:
        try:
            longitude, latitude = record["geometryCenter"]["coordinates"]
            miles = _miles(origin, _coordinates(latitude, longitude))
            if miles > SEARCH_MILES:
                continue
            nearby = True
            metadata = record["metadata"]
            slug = _restaurant_slug(record, metadata)
            if slug is None:
                continue
            name = record.get("description") or slug.replace("-", " ").title()
            restaurant = Restaurant(slug, name, metadata.get("street") or "", miles)
            if slug not in restaurants or miles < restaurants[slug].miles:
                restaurants[slug] = restaurant
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    if nearby and not restaurants:
        raise ValueError("Nearby records did not include a restaurant identifier")
    return sorted(restaurants.values(), key=lambda restaurant: restaurant.miles)


async def _get_json(session, url, *, error, not_found=None, params=None):
    try:
        async with session.get(url, params=params, timeout=ClientTimeout(total=10)) as response:
            if response.status == 404 and not_found:
                raise RestaurantLookupError(not_found)
            response.raise_for_status()
            return await response.json()
    except (ClientError, TimeoutError, ValueError) as err:
        raise RestaurantLookupError(error) from err


async def async_find_restaurants(session, zip_code):
    """Look up the ZIP center and request restaurants within 15 miles."""
    postal = await _get_json(
        session, f"{ZIP_URL}/{zip_code}", error="zip_unavailable", not_found="zip_not_found"
    )
    try:
        place = postal["places"][0]
        origin = _coordinates(place["latitude"], place["longitude"])
    except (IndexError, KeyError, TypeError, ValueError) as err:
        raise RestaurantLookupError("zip_unavailable") from err

    response = await _get_json(
        session,
        f"{BASE_URL}/api/locator/getLocations",
        params={"lat": origin[0], "long": origin[1], "radius": SEARCH_RADIUS, "limit": 100},
        error="locator_unavailable",
    )
    try:
        return parse_locations(response, origin)
    except (AttributeError, KeyError, TypeError, ValueError) as err:
        raise RestaurantLookupError("locator_unavailable") from err
