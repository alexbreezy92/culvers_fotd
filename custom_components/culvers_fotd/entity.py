"""Common device information for restaurant entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_LOCATION, DOMAIN
from .source import restaurant_url


class RestaurantEntity(CoordinatorEntity):
    """Group the forecast and sensors under a restaurant device."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:ice-cream"

    def __init__(self, entry, key):
        super().__init__(entry.runtime_data)
        location = entry.data[CONF_LOCATION]
        self._attr_unique_id = f"{location}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, location)},
            name=entry.title,
            manufacturer="Culver's",
            configuration_url=restaurant_url(location),
        )
