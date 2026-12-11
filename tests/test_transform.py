"""Tests for column mapping, HHMM parsing, cleaning, and derived features."""

from pathlib import Path

import pandas as pd
import pytest

from airline_pipeline.transform.cleaning import (
    add_derived_columns,
    clean_airports,
    clean_flights,
)
from airline_pipeline.transform.columns import AIRPORT_COLUMN_MAP, FLIGHT_COLUMN_MAP
from airline_pipeline.transform.times import (
    build_departure_timestamp,
    hhmm_to_time_string,
    parse_hhmm,
)
from airline_pipeline.validation.contract import load_contract

FLIGHTS_CSV = Path("data/source/flights_2025_01.csv")


def test_parse_hhmm_valid_and_invalid_values() -> None:
    """parse_hhmm handles ints, floats, strings, 2400, and invalid values safely."""
    raw = pd.Series(
        [1530, 905, 5, 0, 2359, 2400, 2575, 9999, -5, float("nan"), "abc"],
        dtype=object,
    )
    hours, minutes = parse_hhmm(raw)
    formatted = hhmm_to_time_string(raw)

    expected_hours = pd.Series(
        [15, 9, 0, 0, 23, 0, pd.NA, pd.NA, pd.NA, pd.NA, pd.NA],
        dtype="Int64",
    )
    expected_minutes = pd.Series(
        [30, 5, 5, 0, 59, 0, pd.NA, pd.NA, pd.NA, pd.NA, pd.NA],
        dtype="Int64",
    )
    expected_str = pd.Series(
        [
            "15:30",
            "09:05",
            "00:05",
            "00:00",
            "23:59",
            "00:00",
            pd.NA,
            pd.NA,
            pd.NA,
            pd.NA,
            pd.NA,
        ],
        dtype="string",
    )

    pd.testing.assert_series_equal(hours, expected_hours)
    pd.testing.assert_series_equal(minutes, expected_minutes)
    pd.testing.assert_series_equal(formatted, expected_str)


def test_build_departure_timestamp_including_2400_rollover() -> None:
    """build_departure_timestamp returns local-naive timestamps and rolls 2400."""
    dates = pd.Series(["2025-01-31", "2025-01-31", "2025-01-31", "2025-01-31"])
    times = pd.Series([905, 2400, "15:45", "bad"], dtype=object)

    ts = build_departure_timestamp(dates, times)

    assert ts.dt.tz is None
    assert ts.iloc[0] == pd.Timestamp("2025-01-31 09:05:00")
    assert ts.iloc[1] == pd.Timestamp("2025-02-01 00:00:00")
    assert ts.iloc[2] == pd.Timestamp("2025-01-31 15:45:00")
    assert pd.isna(ts.iloc[3])


def test_clean_flights_types_normalization_and_immutability() -> None:
    """clean_flights normalizes codes, casts types, and does not mutate input."""
    raw = pd.DataFrame(
        {
            "Year": [2025, 2025],
            "Quarter": [1, 1],
            "Month": [1, 1],
            "DayofMonth": [1, 2],
            "DayOfWeek": [3, 4],
            "FlightDate": ["2025-01-01", "2025-01-02"],
            "Reporting_Airline": [" aa ", "dl"],
            "Flight_Number_Reporting_Airline": [101, 202],
            "Tail_Number": [" n104nn ", ""],
            "OriginAirportID": [12478, 12892],
            "Origin": [" jfk", "lax "],
            "DestAirportID": [12892, 12478],
            "Dest": ["lax ", " jfk"],
            "CRSDepTime": [659, 1400],
            "DepTime": [656.0, 1410.0],
            "DepDelay": [-3.0, float("nan")],
            "CRSArrTime": [1020, 2230],
            "ArrTime": [1013.0, 2245.0],
            "ArrDelay": [-7.0, float("nan")],
            "Cancelled": [0.0, 1.0],
            "CancellationCode": ["   ", " b "],
            "Diverted": [0.0, 0.0],
            "CRSElapsedTime": [381.0, 330.0],
            "ActualElapsedTime": [377.0, float("nan")],
            "AirTime": [345.0, float("nan")],
            "Distance": [2475.0, 2475.0],
            "CarrierDelay": [float("nan"), float("nan")],
            "WeatherDelay": [float("nan"), float("nan")],
            "NASDelay": [float("nan"), float("nan")],
            "SecurityDelay": [float("nan"), float("nan")],
            "LateAircraftDelay": [float("nan"), float("nan")],
        }
    )
    snapshot = raw.copy(deep=True)

    cleaned = clean_flights(raw)

    pd.testing.assert_frame_equal(raw, snapshot)

    assert pd.api.types.is_datetime64_any_dtype(cleaned["flight_date"])
    assert str(cleaned["flight_number"].dtype) == "Int64"
    assert str(cleaned["distance"].dtype) == "float64"
    assert str(cleaned["cancelled"].dtype) == "boolean"
    assert str(cleaned["diverted"].dtype) == "boolean"
    assert str(cleaned["reporting_airline"].dtype) == "string"

    assert cleaned["reporting_airline"].tolist() == ["AA", "DL"]
    assert cleaned["origin"].tolist() == ["JFK", "LAX"]
    assert cleaned["dest"].tolist() == ["LAX", "JFK"]
    assert cleaned["tail_number"].iloc[0] == "N104NN"
    assert pd.isna(cleaned["tail_number"].iloc[1])

    assert cleaned["cancelled"].tolist() == [False, True]
    assert pd.isna(cleaned["cancellation_code"].iloc[0])
    assert cleaned["cancellation_code"].iloc[1] == "B"

    assert cleaned["crs_dep_time"].tolist() == ["06:59", "14:00"]
    assert cleaned["dep_time"].iloc[0] == "06:56"
    assert pd.isna(cleaned["dep_time"].iloc[1])
    assert pd.isna(cleaned["arr_time"].iloc[1])


def test_rename_mapping_covers_contracts() -> None:
    """Every column in flights_v1.yaml and airports_v1.yaml is mapped."""
    flights_contract = load_contract("configs/contracts/flights_v1.yaml")
    airports_contract = load_contract("configs/contracts/airports_v1.yaml")

    assert set(FLIGHT_COLUMN_MAP.keys()) == {c.name for c in flights_contract.columns}
    assert set(AIRPORT_COLUMN_MAP.keys()) == {c.name for c in airports_contract.columns}


def test_add_derived_columns_and_delay_buckets() -> None:
    """add_derived_columns computes calendar, route, is_delayed, and buckets."""
    # Dates: 2025-01-06 (Mon=1) .. 2025-01-13
    df = pd.DataFrame(
        {
            "year": pd.Series([1999] * 8, dtype="Int64"),
            "month": pd.Series([12] * 8, dtype="Int64"),
            "flight_date": pd.to_datetime(
                [
                    "2025-01-06",  # Monday (1)
                    "2025-01-07",  # Tuesday (2)
                    "2025-01-08",  # Wednesday (3)
                    "2025-01-09",  # Thursday (4)
                    "2025-01-10",  # Friday (5)
                    "2025-01-11",  # Saturday (6)
                    "2025-01-12",  # Sunday (7)
                    "2025-01-13",  # Monday (1)
                ]
            ),
            "origin": pd.Series(["JFK"] * 8, dtype="string"),
            "dest": pd.Series(["LAX"] * 8, dtype="string"),
            "crs_dep_time": pd.Series(["08:15"] * 8, dtype="string"),
            "arr_delay": pd.Series(
                [-5.0, 14.0, 15.0, 60.0, 180.0, 200.0, 120.0, float("nan")],
                dtype="float64",
            ),
            "cancelled": pd.Series(
                [False, False, False, False, False, True, False, False],
                dtype="boolean",
            ),
            "diverted": pd.Series(
                [False, False, False, False, False, True, True, False],
                dtype="boolean",
            ),
        }
    )
    snapshot = df.copy(deep=True)

    derived = add_derived_columns(df)
    pd.testing.assert_frame_equal(df, snapshot)

    assert derived["year"].tolist() == [2025] * 8
    assert derived["month"].tolist() == [1] * 8
    assert derived["day"].tolist() == [6, 7, 8, 9, 10, 11, 12, 13]
    assert derived["day_of_week"].tolist() == [1, 2, 3, 4, 5, 6, 7, 1]
    assert derived["route"].tolist() == ["JFK-LAX"] * 8
    assert derived["dep_hour"].tolist() == [8] * 8
    assert derived["crs_dep_ts"].iloc[0] == pd.Timestamp("2025-01-06 08:15:00")

    assert derived["is_delayed"].iloc[:3].tolist() == [False, False, True]
    assert pd.isna(derived["is_delayed"].iloc[7])

    assert derived["delay_bucket"].iloc[0] == "early_or_on_time"
    assert derived["delay_bucket"].iloc[1] == "minor"
    assert derived["delay_bucket"].iloc[2] == "moderate"
    assert derived["delay_bucket"].iloc[3] == "severe"
    assert derived["delay_bucket"].iloc[4] == "extreme"
    assert derived["delay_bucket"].iloc[5] == "cancelled"
    assert derived["delay_bucket"].iloc[6] == "diverted"
    assert pd.isna(derived["delay_bucket"].iloc[7])


def test_clean_airports_basic_behavior() -> None:
    """clean_airports renames id, trims strings, uppercases codes, and casts floats."""
    raw = pd.DataFrame(
        {
            "id": [3682],
            "ident": [" kjfk "],
            "type": [" large_airport "],
            "name": [" John F Kennedy Intl "],
            "latitude_deg": ["40.639801"],
            "longitude_deg": ["-73.7789"],
            "iso_country": [" us "],
            "iso_region": [" US-NY "],
            "municipality": ["   "],
            "iata_code": [" jfk "],
            "icao_code": [" kjfk "],
        }
    )
    snapshot = raw.copy(deep=True)

    cleaned = clean_airports(raw)
    pd.testing.assert_frame_equal(raw, snapshot)

    assert "airport_id" in cleaned.columns
    assert "id" not in cleaned.columns
    assert str(cleaned["airport_id"].dtype) == "Int64"
    assert str(cleaned["latitude_deg"].dtype) == "float64"
    assert cleaned["ident"].iloc[0] == "kjfk"
    assert cleaned["iso_country"].iloc[0] == "US"
    assert cleaned["iata_code"].iloc[0] == "JFK"
    assert cleaned["icao_code"].iloc[0] == "KJFK"
    assert pd.isna(cleaned["municipality"].iloc[0])


def test_clean_flights_crs_dep_2400_rollover_preserved() -> None:
    """CRSDepTime=2400 rolls crs_dep_ts to next day while crs_dep_time is '00:00'."""
    raw = pd.DataFrame(
        {
            "Year": [2025],
            "Quarter": [1],
            "Month": [1],
            "DayofMonth": [31],
            "DayOfWeek": [5],
            "FlightDate": ["2025-01-31"],
            "Reporting_Airline": ["AA"],
            "Flight_Number_Reporting_Airline": [101],
            "Tail_Number": ["N104NN"],
            "OriginAirportID": [12478],
            "Origin": ["JFK"],
            "DestAirportID": [12892],
            "Dest": ["LAX"],
            "CRSDepTime": [2400],
            "DepTime": [2400.0],
            "DepDelay": [0.0],
            "CRSArrTime": [300],
            "ArrTime": [300.0],
            "ArrDelay": [0.0],
            "Cancelled": [0.0],
            "CancellationCode": [None],
            "Diverted": [0.0],
            "CRSElapsedTime": [360.0],
            "ActualElapsedTime": [360.0],
            "AirTime": [330.0],
            "Distance": [2475.0],
            "CarrierDelay": [None],
            "WeatherDelay": [None],
            "NASDelay": [None],
            "SecurityDelay": [None],
            "LateAircraftDelay": [None],
        }
    )

    cleaned = clean_flights(raw)
    assert cleaned["crs_dep_time"].iloc[0] == "00:00"
    assert cleaned["crs_dep_ts"].iloc[0] == pd.Timestamp("2025-02-01 00:00:00")

    derived = add_derived_columns(cleaned)
    assert derived["crs_dep_time"].iloc[0] == "00:00"
    assert derived["crs_dep_ts"].iloc[0] == pd.Timestamp("2025-02-01 00:00:00")
    assert derived["dep_hour"].iloc[0] == 0


@pytest.mark.skipif(
    not FLIGHTS_CSV.is_file(),
    reason="Real BTS flights CSV not present in data/source/.",
)
def test_real_flights_csv_first_5000_rows_clean_and_derive() -> None:
    """First 5000 rows of real flights CSV clean and derive consistent metrics."""
    contract = load_contract("configs/contracts/flights_v1.yaml")
    usecols = [col.name for col in contract.columns]
    raw = pd.read_csv(FLIGHTS_CSV, usecols=usecols, nrows=5000, low_memory=False)

    cleaned = clean_flights(raw)
    derived = add_derived_columns(cleaned)

    expected_new_cols = {
        "year",
        "month",
        "day",
        "day_of_week",
        "route",
        "crs_dep_ts",
        "dep_hour",
        "is_delayed",
        "delay_bucket",
    }
    assert expected_new_cols.issubset(set(derived.columns))

    non_null_delay = derived["arr_delay"].notna()
    assert (
        derived.loc[non_null_delay, "is_delayed"]
        == (derived.loc[non_null_delay, "arr_delay"] >= 15.0)
    ).all()
    assert derived.loc[~non_null_delay, "is_delayed"].isna().all()

    cancelled_rows = derived["cancelled"].fillna(False)
    assert (derived.loc[cancelled_rows, "delay_bucket"] == "cancelled").all()
    diverted_only = derived["diverted"].fillna(False) & (~cancelled_rows)
    assert (derived.loc[diverted_only, "delay_bucket"] == "diverted").all()
