"""Read coordinates from a tracked Home Assistant entity."""

from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er


def tracker_coordinates(hass: HomeAssistant, registry_id: str) -> tuple[float, float]:
    """Return the current coordinates for a registered person or tracker."""
    entry = er.async_get(hass).async_get(registry_id)
    if entry is None or (state := hass.states.get(entry.entity_id)) is None:
        raise ValueError("tracked entity is unavailable")
    if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        raise ValueError("tracked entity is unavailable")

    latitude = state.attributes.get(ATTR_LATITUDE)
    longitude = state.attributes.get(ATTR_LONGITUDE)
    if not isinstance(latitude, int | float) or not isinstance(longitude, int | float):
        raise TypeError("tracked coordinates are unavailable")
    return latitude, longitude
