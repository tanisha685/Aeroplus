"""HHMM time parsing, formatting, and local-naive timestamp builders."""

import math
from typing import Any

import pandas as pd


def _parse_single_hhmm(value: Any) -> tuple[int, int, int] | None:
    """Parse a single HHMM value into (hour, minute, rollover_days) or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        return None

    if isinstance(value, (int, float)):
        if isinstance(value, float) and (
            not math.isfinite(value) or not value.is_integer()
        ):
            return None
        int_val = int(value)
        if int_val < 0 or int_val > 2400:
            return None
        text = f"{int_val:04d}"
    elif isinstance(value, str):
        text = value.strip()
        if not text or not text.isdigit() or len(text) > 4:
            return None
        text = text.zfill(4)
    else:
        return None

    if text == "2400":
        return (0, 0, 1)

    hour = int(text[:2])
    minute = int(text[2:])
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return (hour, minute, 0)
    return None


def _parse_single_hh_colon_mm(value: Any) -> tuple[int, int, int] | None:
    """Parse an 'HH:MM' formatted string into (hour, minute, 0) or None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) != 5 or text[2] != ":":
        return None
    hh, mm = text[:2], text[3:]
    if not (hh.isdigit() and mm.isdigit()):
        return None
    hour, minute = int(hh), int(mm)
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return (hour, minute, 0)
    return None


def parse_hhmm(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Validate HHMM values and return (hour, minute) nullable Int64 Series.

    Rules: left-pads numeric/digit inputs to 4 digits; hour 0-23 and minute
    0-59 are valid; 2400 is valid and maps to 00:00 (next day); invalid
    values become pd.NA without raising.
    """
    hours: list[int | Any] = []
    minutes: list[int | Any] = []
    for val in series.tolist():
        parsed = _parse_single_hhmm(val)
        if parsed is None:
            hours.append(pd.NA)
            minutes.append(pd.NA)
        else:
            hours.append(parsed[0])
            minutes.append(parsed[1])

    return (
        pd.Series(hours, index=series.index, dtype="Int64"),
        pd.Series(minutes, index=series.index, dtype="Int64"),
    )


def hhmm_to_time_string(series: pd.Series) -> pd.Series:
    """Convert HHMM values to 'HH:MM' strings (2400 -> '00:00'), invalid -> pd.NA."""
    hours, minutes = parse_hhmm(series)
    formatted: list[str | Any] = []
    for h, m in zip(hours.tolist(), minutes.tolist(), strict=True):
        if pd.isna(h) or pd.isna(m):
            formatted.append(pd.NA)
        else:
            formatted.append(f"{int(h):02d}:{int(m):02d}")
    return pd.Series(formatted, index=series.index, dtype="string")


def build_departure_timestamp(
    flight_date: pd.Series,
    hhmm_series: pd.Series,
) -> pd.Series:
    """Combine flight_date and HHMM (or 'HH:MM') into a local-naive datetime64.

    BTS departure and arrival times are recorded in the local wall-clock time
    of the respective airport with NO timezone attached. These timestamps are
    therefore local-naive and must never be compared across airports. For 2400,
    one calendar day is added so the timestamp falls on 00:00 of the next day.
    """
    base_dates = pd.to_datetime(flight_date, errors="coerce").dt.normalize()

    hours: list[float] = []
    minutes: list[float] = []
    rollovers: list[float] = []

    for val in hhmm_series.tolist():
        parsed = _parse_single_hhmm(val)
        if parsed is None:
            parsed = _parse_single_hh_colon_mm(val)
        if parsed is None:
            hours.append(float("nan"))
            minutes.append(float("nan"))
            rollovers.append(float("nan"))
        else:
            hours.append(float(parsed[0]))
            minutes.append(float(parsed[1]))
            rollovers.append(float(parsed[2]))

    hour_td = pd.to_timedelta(
        pd.Series(hours, index=hhmm_series.index), unit="h", errors="coerce"
    )
    min_td = pd.to_timedelta(
        pd.Series(minutes, index=hhmm_series.index), unit="m", errors="coerce"
    )
    day_td = pd.to_timedelta(
        pd.Series(rollovers, index=hhmm_series.index), unit="D", errors="coerce"
    )

    return base_dates + hour_td + min_td + day_td
