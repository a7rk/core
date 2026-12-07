"""Config flow for the GeoSphere Austria Warnings integration."""

from typing import Any, override

import probatio
from pygeosphere_warnings import (
    GeoSphereMunicipalityNotFoundError,
    GeoSphereWarningsClient,
    GeoSphereWarningsError,
    Municipality,
)

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    LocationSelector,
    LocationSelectorConfig,
)

from .const import CONF_TRACKED_ENTITY, DOMAIN, LOGGER
from .geo import OutsideAreaError, wgs84_to_epsg31287
from .location import tracker_coordinates


def _build_schema(hass: HomeAssistant) -> probatio.Schema:
    """Return the user step schema defaulting to the Home Assistant location."""
    return probatio.Schema(
        {
            probatio.Required(
                CONF_LOCATION,
                default={
                    CONF_LATITUDE: hass.config.latitude,
                    CONF_LONGITUDE: hass.config.longitude,
                },
            ): LocationSelector(LocationSelectorConfig(radius=False)),
            probatio.Optional(CONF_TRACKED_ENTITY): EntitySelector(
                EntitySelectorConfig(domain=["person", "device_tracker"])
            ),
        }
    )


class GeoSphereConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for GeoSphere Austria Warnings."""

    VERSION = 2

    async def _async_validate_location(
        self, location: dict[str, float], errors: dict[str, str]
    ) -> Municipality | None:
        """Resolve the location to a municipality via the API."""
        client = GeoSphereWarningsClient(async_get_clientsession(self.hass))
        try:
            location_warnings = await client.get_warnings_for_coords(
                location[CONF_LATITUDE], location[CONF_LONGITUDE]
            )
        except GeoSphereMunicipalityNotFoundError:
            errors["base"] = "municipality_not_found"
        except GeoSphereWarningsError:
            errors["base"] = "cannot_connect"
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unexpected exception")
            errors["base"] = "unknown"
        else:
            return location_warnings.municipality
        return None

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if tracked_entity := user_input.get(CONF_TRACKED_ENTITY):
                registry_entry = er.async_get(self.hass).async_get(tracked_entity)
                if registry_entry is None:
                    errors["base"] = "tracked_entity_unavailable"
                else:
                    try:
                        latitude, longitude = tracker_coordinates(
                            self.hass, registry_entry.id
                        )
                        wgs84_to_epsg31287(latitude, longitude)
                    except OutsideAreaError, TypeError, ValueError:
                        errors["base"] = "tracked_entity_unavailable"
                    else:
                        location = {CONF_LATITUDE: latitude, CONF_LONGITUDE: longitude}
                        if await self._async_validate_location(location, errors):
                            await self.async_set_unique_id(
                                f"tracker_{registry_entry.id}"
                            )
                            self._abort_if_unique_id_configured()
                            state = self.hass.states.get(registry_entry.entity_id)
                            return self.async_create_entry(
                                title=state.name if state else registry_entry.entity_id,
                                data={CONF_TRACKED_ENTITY: registry_entry.id},
                            )
            else:
                location = user_input[CONF_LOCATION]
                if municipality := await self._async_validate_location(
                    location, errors
                ):
                    await self.async_set_unique_id(municipality.municipality_id)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=municipality.name,
                        data={
                            CONF_LATITUDE: location[CONF_LATITUDE],
                            CONF_LONGITUDE: location[CONF_LONGITUDE],
                        },
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _build_schema(self.hass), user_input
            ),
            errors=errors,
        )
