"""Home Assistant integration for Culver's Flavor of the Day."""

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform

from .const import CONF_LOCATION, DOMAIN
from .coordinator import CulversCoordinator, schedule_store

PLATFORMS = [Platform.SENSOR, Platform.CALENDAR]


def schedule_yaml_import(hass, config):
    """Import a location supplied by an older YAML configuration."""
    if location := config.get(CONF_LOCATION):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_IMPORT}, data={CONF_LOCATION: location}
            )
        )


async def async_setup(hass, config):
    """Import any legacy top-level configuration."""
    if DOMAIN in config:
        schedule_yaml_import(hass, config[DOMAIN] or {})
    return True


async def async_setup_entry(hass, entry):
    """Restore a restaurant and set up its entities."""
    coordinator = CulversCoordinator(hass, entry.data[CONF_LOCATION], entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    if entry.source == SOURCE_IMPORT and coordinator.cache["title"] != entry.title:
        hass.config_entries.async_update_entry(entry, title=coordinator.cache["title"])
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    """Unload a restaurant's entities."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    """Remove the forecast saved for this restaurant."""
    await schedule_store(hass, entry.data[CONF_LOCATION]).async_remove()
