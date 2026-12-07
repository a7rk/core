"""Tests for tracked locations in GeoSphere Austria Warnings."""

from dataclasses import dataclass
from datetime import UTC, datetime
import math
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from pygeosphere_warnings import GeoSphereConnectionError, Municipality, WeatherWarning
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    load_json_object_fixture,
)
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator

from homeassistant.components.geosphere_austria_warnings.const import (
    CONF_TRACKED_ENTITY,
    DOMAIN,
)
from homeassistant.components.geosphere_austria_warnings.coordinator import (
    UPDATE_INTERVAL,
    GeoSphereUpdateCoordinator,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    CONF_LATITUDE,
    CONF_LOCATION,
    CONF_LONGITUDE,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from . import setup_integration
from .conftest import TEST_LATITUDE as LATITUDE, TEST_LONGITUDE as LONGITUDE

TRACKER_ATTRIBUTES = {ATTR_LATITUDE: LATITUDE, ATTR_LONGITUDE: LONGITUDE}


@dataclass(frozen=True, slots=True)
class TrackedLocationWarnings:
    """The upstream result including optional municipality geometry."""

    municipality: Municipality
    warnings: list[WeatherWarning]
    geometry: dict[str, Any] | None


@pytest.fixture
def tracker(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> er.RegistryEntry:
    """Create a registered person with a real API example location."""
    entry = entity_registry.async_get_or_create("person", "test", "alice")
    hass.states.async_set(entry.entity_id, "home", TRACKER_ATTRIBUTES)
    return entry


@pytest.fixture
def tracked_config_entry(tracker: er.RegistryEntry) -> MockConfigEntry:
    """Create an entry tied to the stable tracker registry ID."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Alice",
        data={CONF_TRACKED_ENTITY: tracker.id},
        unique_id=f"tracker_{tracker.id}",
        version=2,
    )


@pytest.fixture
def geometry() -> dict[str, Any]:
    """Return the real Schwechat geometry for the tracker location."""
    return load_json_object_fixture("get_warnings_for_coords.json", DOMAIN)["geometry"]


@pytest.fixture
def tracked_client(mock_client: AsyncMock, geometry: dict[str, Any]) -> AsyncMock:
    """Mock the unreleased upstream geometry-retention interface."""
    previous = mock_client.get_warnings_for_coords.return_value
    result = TrackedLocationWarnings(
        municipality=previous.municipality,
        warnings=previous.warnings,
        geometry=geometry,
    )
    mock_client.get_warnings_for_coords = AsyncMock(return_value=result)
    return mock_client


async def advance_update(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Advance to the next scheduled coordinator update."""
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("mock_setup_entry")
@pytest.mark.parametrize("domain", ["person", "device_tracker"])
async def test_configure_tracked_entity(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_client: AsyncMock,
    domain: str,
) -> None:
    """The map is overridden by the selected registered tracked entity."""
    tracker = entity_registry.async_get_or_create(domain, "test", "tracked")
    hass.states.async_set(tracker.entity_id, "home", TRACKER_ATTRIBUTES)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_LOCATION: {CONF_LATITUDE: 47.0, CONF_LONGITUDE: 14.0},
            CONF_TRACKED_ENTITY: tracker.entity_id,
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_TRACKED_ENTITY: tracker.id}
    assert result["result"].unique_id == f"tracker_{tracker.id}"
    mock_client.get_warnings_for_coords.assert_awaited_once_with(LATITUDE, LONGITUDE)


@pytest.mark.parametrize(
    "attributes",
    [
        {},
        {ATTR_LATITUDE: math.nan, ATTR_LONGITUDE: LONGITUDE},
        {ATTR_LATITUDE: 30.0, ATTR_LONGITUDE: LONGITUDE},
    ],
)
async def test_configure_rejects_missing_or_invalid_tracker_location(
    hass: HomeAssistant,
    tracker: er.RegistryEntry,
    mock_client: AsyncMock,
    attributes: dict[str, float],
) -> None:
    """Tracker setup does not fall back to the map location."""
    hass.states.async_set(tracker.entity_id, "home", attributes)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_LOCATION: {CONF_LATITUDE: LATITUDE, CONF_LONGITUDE: LONGITUDE},
            CONF_TRACKED_ENTITY: tracker.entity_id,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "tracked_entity_unavailable"}
    mock_client.get_warnings_for_coords.assert_not_awaited()


async def test_tracked_geometry_and_warning_refresh(
    hass: HomeAssistant,
    tracker: er.RegistryEntry,
    tracked_config_entry: MockConfigEntry,
    tracked_client: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Reuse the municipality inside its geometry and fetch outside it."""
    await setup_integration(hass, tracked_config_entry)
    assert tracked_config_entry.state is ConfigEntryState.LOADED
    tracked_client.get_warnings_for_coords.assert_awaited_once_with(
        LATITUDE, LONGITUDE, include_geometry=True
    )
    await advance_update(hass, freezer)
    assert tracked_client.get_warnings_for_coords.await_count == 1

    with patch(
        "homeassistant.components.geosphere_austria_warnings.coordinator.wgs84_to_epsg31287",
        return_value=(636000.0, 474000.0),
    ):
        await advance_update(hass, freezer)
        assert tracked_client.get_warnings_for_coords.await_count == 1

        tracked_client.get_last_modified.return_value = datetime(
            2023, 3, 28, tzinfo=UTC
        )
        await advance_update(hass, freezer)
        assert tracked_client.get_warnings_for_coords.await_count == 2

    hass.states.async_set(
        tracker.entity_id, "not_home", {ATTR_LATITUDE: 48.25, ATTR_LONGITUDE: 16.5}
    )
    await advance_update(hass, freezer)
    assert tracked_client.get_warnings_for_coords.await_count == 3
    tracked_client.get_warnings_for_coords.assert_awaited_with(
        48.25, 16.5, include_geometry=True
    )


async def test_tracker_rename_keeps_identity(
    hass: HomeAssistant,
    tracker: er.RegistryEntry,
    tracked_config_entry: MockConfigEntry,
    tracked_client: AsyncMock,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Resolve a renamed tracker through its stable entity registry ID."""
    await setup_integration(hass, tracked_config_entry)
    coordinator: GeoSphereUpdateCoordinator = tracked_config_entry.runtime_data
    identities = {
        entry.unique_id
        for entry in er.async_entries_for_config_entry(
            entity_registry, tracked_config_entry.entry_id
        )
    }
    entity_registry.async_update_entity(
        tracker.entity_id, new_entity_id="person.renamed"
    )
    hass.states.async_set("person.renamed", "home", TRACKER_ATTRIBUTES)
    await advance_update(hass, freezer)

    assert coordinator.last_update_success
    assert tracked_client.get_warnings_for_coords.await_count == 1
    assert identities == {
        entry.unique_id
        for entry in er.async_entries_for_config_entry(
            entity_registry, tracked_config_entry.entry_id
        )
    }


async def test_tracked_location_unavailable_and_recovers(
    hass: HomeAssistant,
    tracker: er.RegistryEntry,
    tracked_config_entry: MockConfigEntry,
    tracked_client: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An unavailable tracker makes sensors unavailable until it recovers."""
    await setup_integration(hass, tracked_config_entry)
    coordinator: GeoSphereUpdateCoordinator = tracked_config_entry.runtime_data
    hass.states.async_set(tracker.entity_id, STATE_UNAVAILABLE, TRACKER_ATTRIBUTES)
    await advance_update(hass, freezer)

    assert not coordinator.last_update_success
    assert tracked_client.get_warnings_for_coords.await_count == 1
    assert (sensor := hass.states.get("sensor.alice_active_warnings"))
    assert sensor.state == STATE_UNAVAILABLE

    hass.states.async_set(tracker.entity_id, "home", TRACKER_ATTRIBUTES)
    await advance_update(hass, freezer)
    assert coordinator.last_update_success
    assert tracked_client.get_warnings_for_coords.await_count == 1


@pytest.mark.parametrize(
    "geometry", [None, {"type": "MultiPolygon", "coordinates": []}]
)
async def test_missing_geometry_refetches(
    hass: HomeAssistant,
    tracked_config_entry: MockConfigEntry,
    tracked_client: AsyncMock,
    geometry: dict[str, Any] | None,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without usable geometry, do not assume that the tracker is stationary."""
    previous = tracked_client.get_warnings_for_coords.return_value
    tracked_client.get_warnings_for_coords.return_value = TrackedLocationWarnings(
        municipality=previous.municipality,
        warnings=previous.warnings,
        geometry=geometry,
    )
    await setup_integration(hass, tracked_config_entry)
    await advance_update(hass, freezer)
    assert tracked_client.get_warnings_for_coords.await_count == 2


async def test_failed_refresh_retries_changed_warnings(
    hass: HomeAssistant,
    tracked_config_entry: MockConfigEntry,
    tracked_client: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A failed request does not checkpoint the new warning timestamp."""
    await setup_integration(hass, tracked_config_entry)
    coordinator: GeoSphereUpdateCoordinator = tracked_config_entry.runtime_data
    tracked_client.get_last_modified.return_value = datetime(2023, 3, 28, tzinfo=UTC)
    tracked_client.get_warnings_for_coords.side_effect = GeoSphereConnectionError
    await advance_update(hass, freezer)
    assert not coordinator.last_update_success

    tracked_client.get_warnings_for_coords.side_effect = None
    await advance_update(hass, freezer)
    assert coordinator.last_update_success
    assert tracked_client.get_warnings_for_coords.await_count == 3


@pytest.mark.usefixtures("tracked_client")
async def test_tracked_diagnostics_redact_location(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    tracked_config_entry: MockConfigEntry,
) -> None:
    """Do not include tracked entity IDs or geometry in diagnostics."""
    await setup_integration(hass, tracked_config_entry)
    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, tracked_config_entry
    )
    assert diagnostics["entry_data"][CONF_TRACKED_ENTITY] == "**REDACTED**"
    assert diagnostics["location_warnings"]["geometry"] == "**REDACTED**"
