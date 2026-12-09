"""Tests for schema contract loading, validation, and drift enforcement."""

from pathlib import Path

import pandas as pd
import pytest

from airline_pipeline.utils.exceptions import SchemaError
from airline_pipeline.validation.contract import (
    ColumnContract,
    DataContract,
    enforce,
    load_contract,
    validate_schema,
)

FLIGHTS_CSV = Path("data/source/flights_2025_01.csv")


def _sample_contract() -> DataContract:
    return DataContract(
        name="sample",
        version=1,
        columns=[
            ColumnContract(name="flight_date", dtype="date", nullable=False),
            ColumnContract(name="carrier", dtype="string", nullable=False),
            ColumnContract(name="flight_num", dtype="int", nullable=False),
            ColumnContract(name="dep_time", dtype="int", nullable=True),
            ColumnContract(name="distance", dtype="float", nullable=False),
            ColumnContract(name="is_active", dtype="bool", nullable=False),
        ],
    )


def test_perfect_match() -> None:
    """DataFrame matching all contracted columns and dtypes passes enforcement."""
    contract = _sample_contract()
    df = pd.DataFrame(
        {
            "flight_date": ["2025-01-01", "2025-01-02"],
            "carrier": ["AA", "DL"],
            "flight_num": [100, 200],
            "dep_time": [800, 930],
            "distance": [500.0, 1200.5],
            "is_active": [True, False],
        }
    )

    report = validate_schema(df, contract)

    assert report.is_compatible is True
    assert report.missing_columns == []
    assert report.unexpected_columns == []
    assert report.dtype_mismatches == []
    assert enforce(report, fail_on_drift=True) == []


def test_missing_column_is_always_fatal() -> None:
    """Missing required columns are reported and raise SchemaError."""
    contract = _sample_contract()
    df = pd.DataFrame(
        {
            "flight_date": ["2025-01-01"],
            "carrier": ["AA"],
            "flight_num": [100],
            "dep_time": [800],
            "distance": [500.0],
        }
    )

    report = validate_schema(df, contract)

    assert report.is_compatible is False
    assert report.missing_columns == ["is_active"]

    with pytest.raises(SchemaError) as exc_info:
        enforce(report, fail_on_drift=False)
    assert "is_active" in str(exc_info.value)


def test_extra_column_fail_on_drift_both_ways() -> None:
    """Unexpected columns raise when fail_on_drift=True and warn when False."""
    contract = _sample_contract()
    df = pd.DataFrame(
        {
            "flight_date": ["2025-01-01"],
            "carrier": ["AA"],
            "flight_num": [100],
            "dep_time": [800],
            "distance": [500.0],
            "is_active": [True],
            "extra_col": ["surprise"],
        }
    )

    report = validate_schema(df, contract)

    assert report.is_compatible is True
    assert report.unexpected_columns == ["extra_col"]

    warnings = enforce(report, fail_on_drift=False)
    assert len(warnings) == 1
    assert "extra_col" in warnings[0]

    with pytest.raises(SchemaError) as exc_info:
        enforce(report, fail_on_drift=True)
    assert "extra_col" in str(exc_info.value)


def test_wrong_dtype_including_stray_text_and_bad_date() -> None:
    """Numeric columns with stray text and unparseable dates are mismatches."""
    contract = _sample_contract()
    df = pd.DataFrame(
        {
            "flight_date": ["2025-01-01", "not-a-date"],
            "carrier": ["AA", "DL"],
            "flight_num": ["100", "abc"],
            "dep_time": [800, 900],
            "distance": pd.Series(["500.0", "bad"], dtype=object),
            "is_active": [True, False],
        }
    )

    report = validate_schema(df, contract)

    assert report.is_compatible is False
    mismatch_cols = {m.column for m in report.dtype_mismatches}
    assert mismatch_cols == {"flight_date", "flight_num", "distance"}

    with pytest.raises(SchemaError) as exc_info:
        enforce(report, fail_on_drift=False)
    msg = str(exc_info.value)
    assert "flight_date" in msg
    assert "flight_num" in msg
    assert "distance" in msg


def test_nullable_int_as_float_accepted() -> None:
    """Nullable int columns read as float64 due to nulls are accepted."""
    contract = _sample_contract()
    df = pd.DataFrame(
        {
            "flight_date": ["2025-01-01", "2025-01-02"],
            "carrier": ["AA", "DL"],
            "flight_num": [100, 200],
            "dep_time": [800.0, float("nan")],
            "distance": [500.0, 1200.5],
            "is_active": [True, False],
        }
    )

    report = validate_schema(df, contract)

    assert report.is_compatible is True
    assert report.dtype_mismatches == []


def test_non_nullable_int_with_float_rejected() -> None:
    """Non-nullable int columns with float dtype are rejected as mismatches."""
    contract = _sample_contract()
    df = pd.DataFrame(
        {
            "flight_date": ["2025-01-01", "2025-01-02"],
            "carrier": ["AA", "DL"],
            "flight_num": [100.0, 200.0],
            "dep_time": [800, 900],
            "distance": [500.0, 1200.5],
            "is_active": [True, False],
        }
    )

    report = validate_schema(df, contract)

    assert report.is_compatible is False
    assert len(report.dtype_mismatches) == 1
    assert report.dtype_mismatches[0].column == "flight_num"
    assert report.dtype_mismatches[0].expected == "int"

    with pytest.raises(SchemaError) as exc_info:
        enforce(report, fail_on_drift=False)
    assert "flight_num" in str(exc_info.value)


def test_malformed_and_missing_contract_raise_schema_error(tmp_path: Path) -> None:
    """Malformed or missing contract files raise SchemaError with details."""
    malformed = tmp_path / "bad_contract.yaml"
    malformed.write_text(
        "name: flights\n"
        "version: 1\n"
        "columns:\n"
        "  - name: Year\n"
        "    dtype: decimal\n"
        "    nullable: false\n",
        encoding="utf-8",
    )

    with pytest.raises(SchemaError) as exc_info:
        load_contract(malformed)
    assert "dtype" in str(exc_info.value)

    with pytest.raises(SchemaError):
        load_contract(tmp_path / "missing.yaml")


def test_shipped_contracts_load() -> None:
    """Shipped flights_v1.yaml and airports_v1.yaml contracts are valid."""
    flights = load_contract("configs/contracts/flights_v1.yaml")
    airports = load_contract("configs/contracts/airports_v1.yaml")

    assert flights.name == "flights"
    assert len(flights.columns) == 31
    assert airports.name == "airports"
    assert len(airports.columns) == 11


@pytest.mark.skipif(
    not FLIGHTS_CSV.is_file(),
    reason="Real BTS flights CSV not present in data/source/.",
)
def test_real_flights_csv_first_1000_rows_compatible() -> None:
    """First 1000 rows of real flights CSV validate against flights_v1.yaml."""
    contract = load_contract("configs/contracts/flights_v1.yaml")
    df = pd.read_csv(FLIGHTS_CSV, nrows=1000, low_memory=False)
    # Drop trailing empty column introduced by trailing comma in BTS CSV header.
    df = df.loc[:, ~df.columns.str.startswith("Unnamed:")]

    report = validate_schema(df, contract)

    assert report.missing_columns == []
    assert report.dtype_mismatches == []
    assert report.is_compatible is True

    warnings = enforce(report, fail_on_drift=False)
    assert len(warnings) == len(report.unexpected_columns)
    assert len(warnings) > 0
