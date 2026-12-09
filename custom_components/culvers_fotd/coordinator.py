"""Persist and refresh each restaurant's published forecast."""

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import logging

from aiohttp import ClientError, ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import BASE_URL, DOMAIN
from .source import normalize_location, parse_flavor_details, parse_restaurant, restaurant_url

_LOGGER = logging.getLogger(__name__)
CHECK_INTERVAL = timedelta(hours=1)
REFRESH_INTERVAL = timedelta(days=1)
RETRY_INTERVAL = timedelta(hours=6)
DETAIL_RETRY_INTERVAL = timedelta(days=7)
DETAIL_REQUEST_LIMIT = 2
FORECAST_VERSION = 2


class SourceError(Exception):
    """A restaurant page could not be read."""

    def __init__(self, reason, retry=None):
        super().__init__(reason)
        self.reason = reason
        self.retry = retry


def schedule_store(hass, location):
    """Return storage that survives reinstalling the component."""
    return Store(hass, 1, f"{DOMAIN}.{location}")


class CulversCoordinator(DataUpdateCoordinator):
    """Share a single cached schedule across a restaurant's entities."""

    def __init__(self, hass, location, entry=None):
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {location}",
            update_interval=CHECK_INTERVAL, always_update=False,
        )
        self.location = location
        self.store = schedule_store(hass, location)
        self.session = async_get_clientsession(hass)
        self.cache = {}
        self.setup_error = None

    async def async_load(self):
        """Restore the last forecast and refresh deadline."""
        self.cache = await self.store.async_load() or {}
        self.setup_error = self.cache.get("last_error")
        if (
            self.cache.get("forecast")
            and self.cache.get("forecast_version") != FORECAST_VERSION
            and not self.setup_error
            and self._has_regular_refresh_deadline()
        ):
            self.cache.pop("next_refresh", None)

    def _has_regular_refresh_deadline(self):
        """Identify old successful refreshes that did not hit a rate limit."""
        try:
            deadline = datetime.fromisoformat(self.cache.get("next_refresh", ""))
        except (TypeError, ValueError):
            return False
        refresh_time = deadline - REFRESH_INTERVAL
        detail_checks = self.cache.get("detail_checks", {})
        # A detail check from this refresh confirms the ordinary daily deadline.
        if (refresh_time + DETAIL_RETRY_INTERVAL).isoformat() in detail_checks.values():
            return True

        # A rate-limited detail would still be missing metadata and due for a check.
        for slug in set(self.cache["forecast"].values()):
            flavor = self.cache["flavors"][slug]
            if detail_checks.get(slug, "") <= refresh_time.isoformat() and not (
                flavor.get("description") and flavor.get("image_url")
            ):
                return False
        return True

    async def _async_page(self, url):
        try:
            async with self.session.get(url, timeout=ClientTimeout(total=20)) as response:
                if response.status == 429:
                    retry = response.headers.get("Retry-After", "")
                    retry_at = dt_util.utcnow() + timedelta(days=1)
                    if retry.isascii() and retry.isdecimal() and len(retry) < 10:
                        retry_at = max(retry_at, dt_util.utcnow() + timedelta(seconds=int(retry)))
                    elif retry:
                        try:
                            deadline = parsedate_to_datetime(retry)
                            retry_at = max(
                                retry_at, deadline.astimezone(timezone.utc)
                                if deadline.tzinfo else deadline.replace(tzinfo=timezone.utc)
                            )
                        except (ValueError, OverflowError):
                            pass
                    raise SourceError("cannot_connect", retry_at)
                if response.status == 404:
                    raise SourceError("location_not_found")
                response.raise_for_status()
                return str(response.url), await response.text()
        except (ClientError, TimeoutError) as err:
            raise SourceError("cannot_connect") from err

    async def _async_read_forecast(self, url, today):
        final_url, html = await self._async_page(url)
        try:
            if normalize_location(final_url) != self.location:
                raise ValueError
        except ValueError as err:
            raise SourceError("location_not_found") from err
        return await self.hass.async_add_executor_job(parse_restaurant, html, today)

    async def _async_refresh_cache(self, now):
        today = dt_util.as_local(now).date()
        today_key = today.isoformat()
        url = restaurant_url(self.location)
        title, incoming = await self._async_read_forecast(f"{url}?tab=current", today)
        if not any(key >= today_key for key in incoming):
            # The upcoming view can cross into the next month when the current
            # calendar has no more scheduled flavors.
            preview_title, preview = await self._async_read_forecast(url, today)
            title = title or preview_title
            incoming = preview | incoming
        if not any(key >= today_key for key in incoming):
            raise SourceError("no_forecast")
        _LOGGER.debug("Read %d published flavor dates for %s", len(incoming), self.location)

        # Keep published dates through a partial response, including the current
        # month's past dates, and accept any schedule corrections from the site.
        month_start = today.replace(day=1).isoformat()
        forecast = {
            key: slug for key, slug in self.cache.get("forecast", {}).items()
            if key >= month_start
        }
        flavors = dict(self.cache.get("flavors", {}))
        for key, flavor in incoming.items():
            if key < month_start:
                continue
            slug = flavor["slug"]
            forecast[key] = slug
            flavors[slug] = {
                **flavors.get(slug, {}),
                **{field: value for field, value in flavor.items() if value},
            }

        detail_checks = dict(self.cache.get("detail_checks", {}))
        retry_at = now + REFRESH_INTERVAL
        future_slugs = dict.fromkeys(
            forecast[key] for key in sorted(forecast) if key >= today_key
        )
        candidates = [
            slug for slug in future_slugs
            if not (flavors[slug].get("description") and flavors[slug].get("image_url"))
            and detail_checks.get(slug, "") <= now.isoformat()
        ]
        for slug in candidates[:DETAIL_REQUEST_LIMIT]:
            try:
                _, html = await self._async_page(f"{BASE_URL}/flavor-of-the-day/{slug}")
            except SourceError as err:
                if err.reason == "location_not_found":
                    detail_checks[slug] = (now + DETAIL_RETRY_INTERVAL).isoformat()
                    continue
                if err.retry:
                    retry_at = max(retry_at, err.retry)
                break
            details = await self.hass.async_add_executor_job(parse_flavor_details, html)
            flavors[slug].update({key: value for key, value in details.items() if value})
            detail_checks[slug] = (now + DETAIL_RETRY_INTERVAL).isoformat()

        self.cache = {
            "title": title or self.cache.get("title") or self.location,
            "forecast_version": FORECAST_VERSION,
            "forecast": forecast,
            "flavors": flavors,
            "detail_checks": detail_checks,
            "next_refresh": retry_at.isoformat(),
        }
        await self.store.async_save(self.cache)

    async def _async_update_data(self):
        """Serve cached data between network checks and during outages."""
        now = dt_util.utcnow()
        if now.isoformat() >= self.cache.get("next_refresh", ""):
            try:
                await self._async_refresh_cache(now)
            except SourceError as err:
                self.setup_error = err.reason
                if self.config_entry or self.cache.get("forecast") or err.retry:
                    self.cache["last_error"] = err.reason
                    self.cache["next_refresh"] = (err.retry or now + RETRY_INTERVAL).isoformat()
                    await self.store.async_save(self.cache)
                if not self.cache.get("forecast"):
                    raise UpdateFailed(err.reason) from err
                _LOGGER.debug("Using cached schedule for %s: %s", self.location, err.reason)
        if not self.cache.get("forecast"):
            raise UpdateFailed(self.setup_error or "No cached restaurant calendar")
        flavors = self.cache["flavors"]
        return {
            day: flavors[slug] for day, slug in self.cache["forecast"].items()
        }
