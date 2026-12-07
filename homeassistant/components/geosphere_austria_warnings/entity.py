"""Base entity for the GeoSphere Austria Warnings integration."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, CONF_TRACKED_ENTITY, DOMAIN, MANUFACTURER
from .coordinator import GeoSphereUpdateCoordinator


class GeoSphereEntity(CoordinatorEntity[GeoSphereUpdateCoordinator]):
    """Common base entity for all GeoSphere Austria Warnings entities."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(
        self,
        coordinator: GeoSphereUpdateCoordinator,
        description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        if tracked_entity := coordinator.config_entry.data.get(CONF_TRACKED_ENTITY):
            identity = f"tracker_{tracked_entity}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, identity)},
                name=coordinator.config_entry.title,
                manufacturer=MANUFACTURER,
                entry_type=DeviceEntryType.SERVICE,
            )
        else:
            municipality = coordinator.data.location_warnings.municipality
            identity = municipality.municipality_id
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, identity)},
                name=municipality.name,
                manufacturer=MANUFACTURER,
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=coordinator.warnings_portal_url,
            )
        self._attr_unique_id = f"{identity}-{description.key}"
