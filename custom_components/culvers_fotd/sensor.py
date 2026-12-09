"""Today and tomorrow sensors from the cached restaurant forecast."""

from datetime import timedelta

from homeassistant.components.sensor import PLATFORM_SCHEMA as SENSOR_PLATFORM_SCHEMA, SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import schedule_yaml_import
from .const import CONF_LOCATION
from .entity import RestaurantEntity

PLATFORM_SCHEMA = SENSOR_PLATFORM_SCHEMA.extend({vol.Required(CONF_LOCATION): str})


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Import the original YAML sensor platform."""
    schedule_yaml_import(hass, config)


async def async_setup_entry(hass, entry, async_add_entities):
    """Add the restaurant's two flavor sensors."""
    async_add_entities([
        FlavorSensor(entry, 0, "Today's Flavor of the Day"),
        FlavorSensor(entry, 1, "Tomorrow's Flavor of the Day"),
    ])


class FlavorSensor(RestaurantEntity, SensorEntity):
    """Display a custard flavor for a day relative to the local date."""

    def __init__(self, entry, offset, name):
        super().__init__(entry, "today" if offset == 0 else "tomorrow")
        self.offset = offset
        self._attr_name = name

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_change(self.hass, self._async_rollover, hour=0, minute=0, second=0)
        )

    @callback
    def _async_rollover(self, _now):
        self.async_write_ha_state()

    @property
    def _date(self):
        return (dt_util.now().date() + timedelta(days=self.offset)).isoformat()

    @property
    def _flavor(self):
        return self.coordinator.data.get(self._date, {})

    @property
    def native_value(self):
        return self._flavor.get("name")

    @property
    def entity_picture(self):
        return self._flavor.get("image_url")

    @property
    def extra_state_attributes(self):
        flavor = self._flavor
        return {
            "date": self._date,
            "flavor_name": flavor.get("name"),
            "description": flavor.get("description"),
            "image_url": flavor.get("image_url"),
        }
