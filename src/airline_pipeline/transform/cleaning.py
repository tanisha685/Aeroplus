"""Pure DataFrame cleaning and derived-feature transformations."""

from typing import Any

import pandas as pd

from airline_pipeline.transform.columns import rename_airports, rename_flights
from airline_pipeline.transform.times import (
    build_departure_timestamp,
    hhmm_to_time_string,
)
from airline_pipeline.utils.logging_setup import get_logger

DELAY_THRESHOLD_MINUTES = 15.0
DELAY_MODERATE_UPPER_EXCLUSIVE = 60.0
DELAY_SEVERE_UPPER_EXCLUSIVE = 180.0

_FLIGHT_INT_COLS: tuple[str, ...] = (
    "year",
    "quarter",
    "month",
    "day_of_month",
    "day_of_week",
    "flight_number",
    "origin_airport_id",
    "dest_airport_id",
)

_FLIGHT_FLOAT_COLS: tuple[str, ...] = (
    "dep_delay",
    "arr_delay",
    "crs_elapsed_time",
    "actual_elapsed_time",
    "air_time",
    "distance",
    "carrier_delay",
    "weather_delay",
    "nas_delay",
    "security_delay",
    "late_aircraft_delay",
)

_FLIGHT_CODE_COLS: tuple[str, ...] = (
    "reporting_airline",
    "tail_number",
    "origin",
    "dest",
    "cancellation_code",
)

_FLIGHT_TIME_COLS: tuple[str, ...] = (
    "crs_dep_time",
    "dep_time",
    "crs_arr_time",
    "arr_time",
)

_AIRPORT_STRING_COLS: tuple[str, ...] = (
    "ident",
    "type",
    "name",
    "iso_country",
    "iso_region",
    "municipality",
    "iata_code",
    "icao_code",
)

_AIRPORT_UPPER_CODE_COLS: tuple[str, ...] = (
    "iata_code",
    "icao_code",
    "iso_country",
)

logger = get_logger(__name__)


def _clean_string_series(series: pd.Series, *, uppercase: bool = False) -> pd.Series:
    """Trim whitespace, normalize empty strings to pd.NA, and optionally uppercase."""
    cleaned: list[str | Any] = []
    for val in series.tolist():
        if val is None or pd.isna(val):
            cleaned.append(pd.NA)
            continue
        text = str(val).strip()
        if not text:
            cleaned.append(pd.NA)
            continue
        cleaned.append(text.upper() if uppercase else text)
    return pd.Series(cleaned, index=series.index, dtype="string")


def _to_nullable_bool(series: pd.Series) -> pd.Series:
    """Convert 0/1 floats, ints, or bools into nullable boolean dtype."""
    result: list[bool | Any] = []
    for val in series.tolist():
        if val is None or pd.isna(val):
            result.append(pd.NA)
        elif isinstance(val, bool):
            result.append(val)
        elif isinstance(val, (int, float)) and val in (0, 1, 0.0, 1.0):
            result.append(bool(int(val)))
        else:
            result.append(pd.NA)
    return pd.Series(result, index=series.index, dtype="boolean")


def _count_non_blank(series: pd.Series) -> pd.Series:
    """Return boolean mask of values that are non-null and non-blank."""
    mask: list[bool] = []
    for val in series.tolist():
        if val is None or pd.isna(val):
            mask.append(False)
        elif isinstance(val, str) and not val.strip():
            mask.append(False)
        else:
            mask.append(True)
    return pd.Series(mask, index=series.index, dtype=bool)


def clean_flights(df: pd.DataFrame) -> pd.DataFrame:
    """Return a cleaned flights DataFrame without mutating the input."""
    out = rename_flights(df).copy()

    if "flight_date" in out.columns:
        out["flight_date"] = pd.to_datetime(
            out["flight_date"], errors="coerce"
        ).dt.normalize()

    for col in _FLIGHT_INT_COLS:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("Int64")

    for col in _FLIGHT_FLOAT_COLS:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")

    for col in ("cancelled", "diverted"):
        if col in out.columns:
            out[col] = _to_nullable_bool(out[col])

    for col in _FLIGHT_CODE_COLS:
        if col in out.columns:
            out[col] = _clean_string_series(out[col], uppercase=True)

    if "flight_date" in out.columns and "crs_dep_time" in out.columns:
        out["crs_dep_ts"] = build_departure_timestamp(
            out["flight_date"], out["crs_dep_time"]
        )

    unparseable_times = 0
    for col in _FLIGHT_TIME_COLS:
        if col in out.columns:
            raw_col = out[col]
            non_blank = _count_non_blank(raw_col)
            parsed = hhmm_to_time_string(raw_col)
            unparseable_times += int((non_blank & parsed.isna()).sum())
            out[col] = parsed

    if "cancelled" in out.columns:
        cancelled_mask = out["cancelled"].fillna(False).astype(bool)
        for col in ("dep_time", "arr_time"):
            if col in out.columns:
                out[col] = out[col].mask(cancelled_mask, pd.NA)

    logger.info(
        "Cleaned flights dataset.",
        extra={"rows": len(out), "unparseable_times": unparseable_times},
    )
    return out


def clean_airports(df: pd.DataFrame) -> pd.DataFrame:
    """Return a cleaned airports DataFrame without mutating the input."""
    out = rename_airports(df).copy()

    if "airport_id" in out.columns:
        out["airport_id"] = pd.to_numeric(out["airport_id"], errors="coerce").astype(
            "Int64"
        )

    for col in ("latitude_deg", "longitude_deg"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")

    for col in _AIRPORT_STRING_COLS:
        if col in out.columns:
            out[col] = _clean_string_series(
                out[col],
                uppercase=col in _AIRPORT_UPPER_CODE_COLS,
            )

    logger.info("Cleaned airports dataset.", extra={"rows": len(out)})
    return out


def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add calendar, route, timestamp, and delay columns without mutating input.

    Reuses an existing ``crs_dep_ts`` column computed by ``clean_flights`` so
    raw ``2400`` departures retain their +1 day rollover. If ``crs_dep_ts`` is
    absent, falls back to building it from ``flight_date`` and ``crs_dep_time``
    (note: this fallback cannot distinguish ``2400`` from ``0000`` once
    ``crs_dep_time`` has been normalized to ``"00:00"``).
    """
    out = df.copy()

    flight_dates = pd.to_datetime(out["flight_date"], errors="coerce")
    out["year"] = flight_dates.dt.year.astype("Int64")
    out["month"] = flight_dates.dt.month.astype("Int64")
    out["day"] = flight_dates.dt.day.astype("Int64")
    out["day_of_week"] = (flight_dates.dt.day_of_week + 1).astype("Int64")

    origin = out["origin"].astype("string")
    dest = out["dest"].astype("string")
    out["route"] = (origin + "-" + dest).astype("string")

    if "crs_dep_ts" not in out.columns:
        out["crs_dep_ts"] = build_departure_timestamp(flight_dates, out["crs_dep_time"])

    dep_hour_str = (
        out["crs_dep_time"].astype("string").str.extract(r"^(\d{2}):\d{2}$")[0]
    )
    out["dep_hour"] = pd.to_numeric(dep_hour_str, errors="coerce").astype("Int64")

    arr_delay = pd.to_numeric(out["arr_delay"], errors="coerce")
    valid_delay = arr_delay.notna()

    is_delayed = pd.Series(pd.NA, index=out.index, dtype="boolean")
    is_delayed.loc[valid_delay] = arr_delay.loc[valid_delay] >= DELAY_THRESHOLD_MINUTES
    out["is_delayed"] = is_delayed

    is_cancelled = out["cancelled"].fillna(False).astype(bool)
    is_diverted = out["diverted"].fillna(False).astype(bool)
    not_special = (~is_cancelled) & (~is_diverted) & valid_delay

    bucket = pd.Series(pd.NA, index=out.index, dtype="string")
    bucket.loc[not_special & (arr_delay <= 0)] = "early_or_on_time"
    bucket.loc[
        not_special & (arr_delay > 0) & (arr_delay < DELAY_THRESHOLD_MINUTES)
    ] = "minor"
    bucket.loc[
        not_special
        & (arr_delay >= DELAY_THRESHOLD_MINUTES)
        & (arr_delay < DELAY_MODERATE_UPPER_EXCLUSIVE)
    ] = "moderate"
    bucket.loc[
        not_special
        & (arr_delay >= DELAY_MODERATE_UPPER_EXCLUSIVE)
        & (arr_delay < DELAY_SEVERE_UPPER_EXCLUSIVE)
    ] = "severe"
    bucket.loc[not_special & (arr_delay >= DELAY_SEVERE_UPPER_EXCLUSIVE)] = "extreme"

    bucket.loc[is_diverted & (~is_cancelled)] = "diverted"
    bucket.loc[is_cancelled] = "cancelled"
    out["delay_bucket"] = bucket

    return out
