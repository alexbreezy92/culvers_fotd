"""Expose published flavor dates in Home Assistant's calendar."""

from datetime import date, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.util import dt as dt_util

from .entity import RestaurantEntity


async def async_setup_entry(hass, entry, async_add_entities):
    """Add one forecast calendar for the restaurant."""
    async_add_entities([FlavorCalendar(entry, "forecast")])


class FlavorCalendar(RestaurantEntity, CalendarEntity):
    """Read all-day custard events from local storage."""

    _attr_name = "Flavor Forecast"

    @property
    def event(self):
        today = dt_util.now().date()
        return next((event for event in self._events() if event.start >= today), None)

    async def async_get_events(self, hass, start_date, end_date):
        return [
            event for event in self._events()
            if event.end_datetime_local > start_date and event.start_datetime_local < end_date
        ]

    def _events(self):
        for key, flavor in sorted(self.coordinator.data.items()):
            start = date.fromisoformat(key)
            details = "\n\n".join(
                flavor[field] for field in ("description", "image_url") if flavor.get(field)
            )
            yield CalendarEvent(
                summary=flavor["name"], start=start, end=start + timedelta(days=1),
                description=details or None, uid=f"{self.unique_id}_{key}",
            )
