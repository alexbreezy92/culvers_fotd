"""Configure a restaurant from the Home Assistant Integrations screen."""

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .const import CONF_LOCATION, DOMAIN
from .coordinator import CulversCoordinator
from .locator import RestaurantLookupError, async_find_restaurants
from .source import normalize_location

CONF_ZIP_CODE = "zip_code"


class CulversConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create one config entry per restaurant."""

    VERSION = 1

    def __init__(self):
        self._zip_code = ""
        self._restaurants = {}

    async def async_step_user(self, user_input=None):
        """Find available restaurants near a ZIP code."""
        errors = {}
        if user_input is not None:
            self._zip_code = user_input[CONF_ZIP_CODE].strip()
            if not re.fullmatch(r"[0-9]{5}", self._zip_code):
                errors[CONF_ZIP_CODE] = "invalid_zip"
            else:
                try:
                    restaurants = await async_find_restaurants(
                        async_get_clientsession(self.hass), self._zip_code
                    )
                except RestaurantLookupError as err:
                    errors["base"] = str(err)
                else:
                    configured = {entry.unique_id for entry in self._async_current_entries()}
                    self._restaurants = {
                        restaurant.slug: restaurant.label
                        for restaurant in restaurants if restaurant.slug not in configured
                    }
                    if self._restaurants:
                        return await self.async_step_restaurant()
                    errors["base"] = "all_configured" if restaurants else "no_restaurants"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ZIP_CODE, default=self._zip_code): str}),
            errors=errors,
        )

    async def async_step_restaurant(self, user_input=None):
        """Add the selected restaurant and seed its forecast cache."""
        errors = {}
        if user_input is not None:
            location = user_input[CONF_LOCATION]
            if location not in self._restaurants:
                errors[CONF_LOCATION] = "invalid_restaurant"
            else:
                await self.async_set_unique_id(location)
                self._abort_if_unique_id_configured()
                coordinator = CulversCoordinator(self.hass, location)
                await coordinator.async_load()
                await coordinator.async_refresh()
                if coordinator.last_update_success:
                    return self.async_create_entry(
                        title=coordinator.cache["title"], data={CONF_LOCATION: location}
                    )
                await self.async_set_unique_id(None)
                errors["base"] = coordinator.setup_error or "cannot_connect"

        return self.async_show_form(
            step_id="restaurant",
            description_placeholders={"zip_code": self._zip_code},
            data_schema=vol.Schema({
                vol.Required(CONF_LOCATION): SelectSelector(SelectSelectorConfig(
                    options=[
                        {"value": slug, "label": label}
                        for slug, label in self._restaurants.items()
                    ],
                    mode=SelectSelectorMode.DROPDOWN,
                )),
            }),
            errors=errors,
        )

    async def async_step_import(self, user_input):
        """Keep older YAML configurations usable by importing their restaurant."""
        try:
            location = normalize_location(user_input[CONF_LOCATION])
        except ValueError:
            return self.async_abort(reason="invalid_location")
        await self.async_set_unique_id(location)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=location.replace("-", " ").title(), data={CONF_LOCATION: location}
        )
