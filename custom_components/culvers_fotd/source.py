"""Parse published restaurant schedules and custard details."""

from datetime import date, datetime, timedelta
import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .const import BASE_URL

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FLAVOR_KEYS = {
    "flavor", "flavors", "flavorofday", "flavoroftheday", "flavorsoftheday",
    "dailyflavor", "custard", "flavorcalendar", "flavorschedule", "flavorofthedaycalendar",
}
MONTHS = {
    name: number for number, name in enumerate(
        ("January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"), start=1
    )
}


def normalize_location(value):
    """Accept a restaurant page URL or its slug."""
    value = value.strip().lower()
    if "://" in value:
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or url.netloc not in (
            "www.culvers.com", "culvers.com"
        ):
            raise ValueError("Expected a Culver's restaurant page")
        match = re.fullmatch(r"/restaurants/([^/]+)/?", url.path)
        value = match[1] if match else ""
    if len(value) > 120 or not SLUG.fullmatch(value):
        raise ValueError("Expected a restaurant slug")
    return value


def restaurant_url(location):
    return f"{BASE_URL}/restaurants/{location}"


def _fields(node):
    return {re.sub(r"[^a-z0-9]", "", key.lower()): value for key, value in node.items()}


def _first(fields, *keys):
    return next((fields[key] for key in keys if fields.get(key)), None)


def _text(value):
    return BeautifulSoup(value, "html.parser").get_text(" ", strip=True) if isinstance(value, str) else ""


def _image(value):
    if isinstance(value, dict):
        value = _first(_fields(value), "url", "src", "imageurl")
    if not isinstance(value, str) or not value.strip():
        return ""
    url = urljoin(BASE_URL, value)
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.netloc in ("cdn.culvers.com", "www.culvers.com"):
        return url
    return ""


def _flavor(fields, explicit=False):
    name = _text(_first(fields, "flavorname", "flavorofdayname", "flavorofthedayname"))
    if explicit and not name:
        name = _text(_first(fields, "name", "displayname", "title", "menuitemname"))
    if not name:
        return None
    slug = _text(_first(fields, "flavorslug", "flavorofdayslug", "flavorofthedayslug", "slug", "urlslug"))
    slug = slug or re.sub(r"[^a-z0-9]+", "-", re.sub(r"[®™'’]", "", name.lower())).strip("-")
    if not SLUG.fullmatch(slug):
        return None
    return {
        "slug": slug,
        "name": name,
        "description": _text(_first(fields, "flavordescription", "flavorofthedaydescription", "flavorofdaydescription", "description", "longdescription")),
        "image_url": _image(_first(fields, "flavorimageurl", "flavorofthedayimageurl", "imageurl", "image", "imagepath", "imageasset")),
    }


def _iso_date(value):
    if not isinstance(value, str):
        return None
    try:
        if re.match(r"\d{4}-\d{2}-\d{2}(?:$|[T ])", value):
            return date.fromisoformat(value[:10])
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value):
            return datetime.strptime(value, "%m/%d/%Y").date()
    except ValueError:
        pass
    return None


def _structured_rows(node, day=None, explicit=False, depth=0):
    if depth > 40:
        return
    if isinstance(node, list):
        for item in node:
            yield from _structured_rows(item, day, explicit, depth + 1)
    elif isinstance(node, dict):
        fields = _fields(node)
        day = _iso_date(_first(
            fields, "date", "ondate", "flavordate", "featuredate", "startdate", "scheduledate",
            "calendardate", "flavorofdaydate", "flavorofthedaydate",
        )) or day
        kind = _first(fields, "featuretype", "menutype", "type")
        if isinstance(kind, str):
            explicit |= re.sub(r"[^a-z]", "", kind.lower()) in FLAVOR_KEYS
        if day and (flavor := _flavor(fields, explicit)):
            yield day, flavor
        for key, child in node.items():
            field = re.sub(r"[^a-z0-9]", "", key.lower())
            key_day = _iso_date(key)
            is_flavor = field in FLAVOR_KEYS or (
                explicit and field in {"item", "items", "menuitem", "data"}
            )
            if isinstance(child, (dict, list)):
                yield from _structured_rows(
                    child, key_day or day, is_flavor or bool(key_day and explicit), depth + 1
                )
            elif day and field in {"flavor", "flavorofday", "flavoroftheday"}:
                if flavor := _flavor({"flavorname": child}):
                    yield day, flavor


def _calendar_date(label, today):
    match = re.search(r"\b([A-Za-z]+)\s+(\d{1,2})$", label)
    if not match or not (month := MONTHS.get(match[1])):
        return None
    dates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            dates.append(date(year, month, int(match[2])))
        except ValueError:
            continue
    return min(dates, key=lambda day: abs(day - today), default=None)


def _rendered_rows(soup, today):
    published_today = today
    for heading in soup.find_all("h3"):
        label = heading.get_text(" ", strip=True)
        if (day := _calendar_date(label, today)) is None:
            continue
        if label.startswith("Today "):
            published_today = day
        image = ""
        for element in heading.next_elements:
            if not isinstance(element, Tag):
                continue
            if element.name in ("h1", "h2", "h3", "footer"):
                break
            if element.name == "img":
                candidate = _image(element.get("src"))
                if "/menu-item-detail/" in candidate:
                    image = candidate
            if element.name == "a":
                path = urlsplit(element.get("href", "")).path
                if match := re.fullmatch(r"/flavor-of-the-day/([^/]+)/?", path):
                    if flavor := _flavor(
                        {"name": element.get_text(" ", strip=True), "slug": match[1], "image": image},
                        explicit=True,
                    ):
                        yield day, flavor
                        break
    heading = soup.select_one('h2[class*="RestaurantFlavorContentHeading"]')
    if heading and heading.parent:
        image = heading.parent.find("img") or heading.parent.parent.find("img")
        if flavor := _flavor(
            {"name": heading.get_text(" ", strip=True), "image": image.get("src") if image else None},
            explicit=True,
        ):
            yield published_today, flavor


def parse_restaurant(html, today):
    """Read visible calendar rows and prefer dated embedded records."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    forecast = {}
    rows = list(_rendered_rows(soup, today))
    for script in soup.find_all("script", id="__NEXT_DATA__"):
        try:
            payload = json.loads(script.string or "")
        except (ValueError, RecursionError):
            continue
        rows.extend(_structured_rows(payload))
    for day, flavor in rows:
        if not today - timedelta(days=31) <= day <= today + timedelta(days=92):
            continue
        key = day.isoformat()
        previous = forecast.get(key, {})
        if previous.get("slug") == flavor["slug"]:
            previous.update({field: value for field, value in flavor.items() if value})
        else:
            forecast[key] = flavor
    return title, forecast


def parse_flavor_details(html):
    """Read description and image from a published flavor detail page."""
    soup = BeautifulSoup(html, "html.parser")
    description = soup.select_one('[class*="PrimaryContentDescription"]')
    image = soup.select_one('meta[property="og:image"]')
    return {
        "description": description.get_text(" ", strip=True) if description else "",
        "image_url": _image(image.get("content")) if image else "",
    }
