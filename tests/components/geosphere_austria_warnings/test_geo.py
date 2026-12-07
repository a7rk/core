"""Tests for the GeoSphere coordinate and geometry helpers."""

import math

import pytest

from homeassistant.components.geosphere_austria_warnings.geo import (
    OutsideAreaError,
    PointRelation,
    PreparedGeometry,
    classify_point_in_geometry,
    prepare_geojson_geometry,
    wgs84_to_epsg31287,
)


@pytest.mark.parametrize(
    ("latitude", "longitude", "expected_easting", "expected_northing"),
    [
        (48.2082, 16.3738, 625923.3384, 483187.2020),
        (47.2692, 11.4041, 254126.5367, 376223.1194),
        # Austria's southern tip; also exercises the padded latitude bound.
        (46.3723, 14.56528, 494822.2457, 275473.4806),
    ],
)
def test_wgs84_to_epsg31287_matches_proj_reference(
    latitude: float,
    longitude: float,
    expected_easting: float,
    expected_northing: float,
) -> None:
    """Match the explicit inverse EPSG:1618 PROJ pipeline within 5 cm."""
    easting, northing = wgs84_to_epsg31287(latitude, longitude)

    assert math.hypot(easting - expected_easting, northing - expected_northing) < 0.05


@pytest.mark.parametrize(
    ("latitude", "longitude", "error"),
    [
        pytest.param(91.0, 10.0, ValueError, id="invalid-latitude"),
        pytest.param(47.0, 181.0, ValueError, id="invalid-longitude"),
        pytest.param(math.nan, 10.0, ValueError, id="non-finite"),
        pytest.param(50.0, 14.0, OutsideAreaError, id="outside-area"),
    ],
)
def test_wgs84_to_epsg31287_rejects_invalid_coordinates(
    latitude: float, longitude: float, error: type[Exception]
) -> None:
    """Invalid coordinates and coordinates outside the supported area are rejected."""
    with pytest.raises(error):
        wgs84_to_epsg31287(latitude, longitude)


@pytest.fixture
def prepared_geometry() -> PreparedGeometry:
    """Prepare a MultiPolygon with a hole and a second component."""
    return prepare_geojson_geometry(
        {
            "type": "MultiPolygon",
            "coordinates": [
                [
                    [[0, 0], [4000, 0], [4000, 4000], [0, 4000], [0, 0]],
                    [
                        [1000, 1000],
                        [2000, 1000],
                        [2000, 2000],
                        [1000, 2000],
                        [1000, 1000],
                    ],
                ],
                [[[6000, 0], [8000, 0], [8000, 4000], [6000, 4000], [6000, 0]]],
            ],
        }
    )


@pytest.mark.parametrize(
    ("easting", "northing", "expected"),
    [
        pytest.param(500, 3000, PointRelation.INSIDE, id="interior"),
        pytest.param(4500, 3000, PointRelation.OUTSIDE, id="between-components"),
        pytest.param(7000, 3000, PointRelation.INSIDE, id="second-component"),
        pytest.param(1500, 1500, PointRelation.OUTSIDE, id="inside-hole"),
        pytest.param(0, 3000, PointRelation.OUTSIDE, id="exterior-edge"),
        pytest.param(375, 3000, PointRelation.INSIDE, id="near-edge-interior"),
        pytest.param(-376, 3000, PointRelation.OUTSIDE, id="outside-geometry"),
    ],
)
def test_classify_multipolygon(
    prepared_geometry: PreparedGeometry,
    easting: float,
    northing: float,
    expected: PointRelation,
) -> None:
    """Classify points as inside or outside the geometry."""
    assert classify_point_in_geometry(easting, northing, prepared_geometry) is expected
