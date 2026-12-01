"""Coordinate validation and WGS84 <-> UTM Zone 44N (EPSG:32644) projection."""

from __future__ import annotations

import math
from dataclasses import dataclass

from pyproj import Transformer

WGS84_CRS = "EPSG:4326"
CHENNAI_UTM_CRS = "EPSG:32644"

# Operational bounds covering Greater Chennai and immediate surroundings
CHENNAI_BOUNDS = {
    "min_lat": 12.70,
    "max_lat": 13.45,
    "min_lon": 79.85,
    "max_lon": 80.45,
}

_WGS84_TO_UTM44N = Transformer.from_crs(WGS84_CRS, CHENNAI_UTM_CRS, always_xy=True)


@dataclass(frozen=True)
class UtmProjectionResult:
    """Projected UTM Zone 44N coordinates and spatial validity flags."""

    latitude: float
    longitude: float
    utm_easting_m: float
    utm_northing_m: float
    utm_crs: str
    in_chennai_bounds: bool
    in_utm44n_band: bool


def is_valid_wgs84(latitude: float | None, longitude: float | None) -> bool:
    """Return True if latitude and longitude are finite WGS84 coordinates."""
    if latitude is None or longitude is None:
        return False
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return False
    return -90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0


def project_to_utm44n(latitude: float, longitude: float) -> UtmProjectionResult:
    """Validate WGS84 coordinates and project them to UTM Zone 44N (EPSG:32644)."""
    if not is_valid_wgs84(latitude, longitude):
        raise ValueError(f"Invalid WGS84 coordinates: lat={latitude}, lon={longitude}")

    easting, northing = _WGS84_TO_UTM44N.transform(longitude, latitude)
    in_chennai = (
        CHENNAI_BOUNDS["min_lat"] <= latitude <= CHENNAI_BOUNDS["max_lat"]
        and CHENNAI_BOUNDS["min_lon"] <= longitude <= CHENNAI_BOUNDS["max_lon"]
    )
    in_band = 78.0 <= longitude <= 84.0

    return UtmProjectionResult(
        latitude=round(latitude, 7),
        longitude=round(longitude, 7),
        utm_easting_m=round(float(easting), 3),
        utm_northing_m=round(float(northing), 3),
        utm_crs=CHENNAI_UTM_CRS,
        in_chennai_bounds=in_chennai,
        in_utm44n_band=in_band,
    )
