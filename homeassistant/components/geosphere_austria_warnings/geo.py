"""Coordinate and geometry helpers for GeoSphere Austria data."""

from collections.abc import Mapping
from enum import StrEnum
import math
from typing import Any

from pyproj import Transformer
from shapely.errors import GEOSException
from shapely.geometry import MultiPolygon, Point, shape


class PointRelation(StrEnum):
    """Relation of a point to a GeoJSON polygon geometry."""

    INSIDE = "inside"
    OUTSIDE = "outside"


class OutsideAreaError(Exception):
    """Raised when valid WGS 84 coordinates are outside the supported area."""


type PreparedGeometry = MultiPolygon

# Use the inverse EPSG:1618 transformation, which does not require a grid file.
_TRANSFORMER = Transformer.from_pipeline(
    "+proj=pipeline "
    "+step +proj=unitconvert +xy_in=deg +xy_out=rad "
    "+step +proj=push +v_3 "
    "+step +proj=cart +ellps=WGS84 "
    "+step +inv +proj=helmert +x=577.326 +y=90.129 +z=463.919 "
    "+rx=5.137 +ry=1.474 +rz=5.297 +s=2.4232 +convention=position_vector "
    "+step +inv +proj=cart +ellps=bessel "
    "+step +proj=pop +v_3 "
    "+step +proj=lcc +lat_0=47.5 +lon_0=13.3333333333333 "
    "+lat_1=49 +lat_2=46 +x_0=400000 +y_0=400000 +ellps=bessel"
)

# Pad the EPSG area of use to include Austria's southern tip.
_AREA_LAT_MIN = 46.3
_AREA_LON_MIN = 9.43
_AREA_LAT_MAX = 49.12
_AREA_LON_MAX = 17.27


def _finite_number(value: float, label: str) -> float:
    """Check that a numeric value is finite."""
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return value


def wgs84_to_epsg31287(latitude: float, longitude: float) -> tuple[float, float]:
    """Transform WGS 84 latitude/longitude to EPSG:31287 easting/northing."""
    latitude = _finite_number(latitude, "latitude")
    longitude = _finite_number(longitude, "longitude")
    if not -90 <= latitude <= 90:
        raise ValueError("latitude must be between -90 and 90 degrees")
    if not -180 <= longitude <= 180:
        raise ValueError("longitude must be between -180 and 180 degrees")
    if not _AREA_LAT_MIN <= latitude <= _AREA_LAT_MAX:
        raise OutsideAreaError("latitude falls outside the supported Austria area")
    if not _AREA_LON_MIN <= longitude <= _AREA_LON_MAX:
        raise OutsideAreaError("longitude falls outside the supported Austria area")
    return _TRANSFORMER.transform(longitude, latitude, errcheck=True)


def prepare_geojson_geometry(geometry: Mapping[str, Any]) -> PreparedGeometry:
    """Prepare a valid GeoJSON MultiPolygon for repeated point checks."""
    if geometry.get("type") != "MultiPolygon":
        raise ValueError("geometry must be a GeoJSON MultiPolygon")
    try:
        polygon = shape(geometry)
    except (GEOSException, IndexError, KeyError, TypeError, ValueError) as err:
        raise ValueError("invalid MultiPolygon geometry") from err
    if (
        not isinstance(polygon, MultiPolygon)
        or polygon.is_empty
        or not polygon.is_valid
    ):
        raise ValueError("invalid MultiPolygon geometry")
    return polygon


def classify_point_in_geometry(
    easting: float, northing: float, geometry: PreparedGeometry
) -> PointRelation:
    """Classify a projected point as inside or outside the geometry."""
    easting = _finite_number(easting, "easting")
    northing = _finite_number(northing, "northing")
    point = Point(easting, northing)
    if geometry.contains(point):
        return PointRelation.INSIDE
    return PointRelation.OUTSIDE
