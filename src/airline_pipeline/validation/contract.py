"""Schema contract loading, validation, and drift policy enforcement."""

import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from airline_pipeline.utils.exceptions import SchemaError

ContractDtype = Literal["string", "int", "float", "date", "bool"]


class ColumnContract(BaseModel):
    """Schema specification for a single column in a tabular dataset."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    dtype: ContractDtype
    nullable: bool
    min: int | float | None = None
    max: int | float | None = None
    allowed_values: list[Any] | None = None

    @model_validator(mode="after")
    def _validate_bounds(self) -> "ColumnContract":
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError(
                f"Column '{self.name}': min ({self.min}) "
                f"cannot exceed max ({self.max})."
            )
        return self


class DataContract(BaseModel):
    """Top-level schema contract defining expected columns and types."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: int | str
    columns: list[ColumnContract] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_unique_columns(self) -> "DataContract":
        seen: set[str] = set()
        duplicates: list[str] = []
        for col in self.columns:
            if col.name in seen:
                duplicates.append(col.name)
            seen.add(col.name)
        if duplicates:
            dup_list = ", ".join(sorted(set(duplicates)))
            raise ValueError(f"Duplicate column definitions: {dup_list}")
        return self


@dataclass(frozen=True)
class DtypeMismatch:
    """Details of an incompatible column dtype."""

    column: str
    expected: str
    actual: str


@dataclass(frozen=True)
class SchemaReport:
    """Result of validating a DataFrame against a DataContract."""

    missing_columns: list[str]
    unexpected_columns: list[str]
    dtype_mismatches: list[DtypeMismatch]
    is_compatible: bool


def _format_validation_error(exc: ValidationError) -> str:
    """Format Pydantic validation errors into a readable summary."""
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(segment) for segment in err["loc"]) or "<root>"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


def load_contract(path: str | Path) -> DataContract:
    """Load and validate a YAML schema contract, raising SchemaError if invalid."""
    contract_path = Path(path)
    if not contract_path.is_file():
        raise SchemaError(f"Contract file not found: '{contract_path}'.")

    try:
        raw_content = contract_path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw_content)
    except (OSError, yaml.YAMLError) as exc:
        raise SchemaError(
            f"Failed to read or parse contract file '{contract_path}': {exc}"
        ) from None

    if not isinstance(data, dict):
        raise SchemaError(
            f"Invalid contract in '{contract_path}': expected a YAML mapping."
        )

    try:
        return DataContract(**data)
    except ValidationError as exc:
        raise SchemaError(
            f"Invalid contract in '{contract_path}': {_format_validation_error(exc)}"
        ) from None


def _is_string_series(series: pd.Series) -> bool:
    """Check whether a Series holds string values (including pandas 3 str/object)."""
    if pd.api.types.is_string_dtype(series):
        return True
    if pd.api.types.is_object_dtype(series):
        non_null = series.dropna()
        return all(isinstance(val, str) for val in non_null)
    return False


def _is_int_series(series: pd.Series, nullable: bool) -> bool:
    """Check integer compatibility, allowing nullable floats with integral values."""
    if pd.api.types.is_bool_dtype(series):
        return False
    if pd.api.types.is_integer_dtype(series):
        return True
    if nullable and pd.api.types.is_float_dtype(series):
        non_null = series.dropna()
        return all(
            isinstance(val, (int, float))
            and math.isfinite(val)
            and float(val).is_integer()
            for val in non_null
        )
    return False


def _is_float_series(series: pd.Series) -> bool:
    """Check float compatibility (accepts int or float dtypes, rejects bool/text)."""
    if pd.api.types.is_bool_dtype(series):
        return False
    return bool(
        pd.api.types.is_float_dtype(series) or pd.api.types.is_integer_dtype(series)
    )


def _is_date_series(series: pd.Series) -> bool:
    """Check date compatibility, allowing string columns that parse as dates."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if not (
        pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series)
    ):
        return False

    non_null = series.dropna()
    if non_null.empty:
        return True
    if not all(isinstance(val, (str, date, datetime)) for val in non_null):
        return False

    try:
        pd.to_datetime(non_null, format="mixed", errors="raise")
        return True
    except Exception:
        return False


def _is_dtype_compatible(series: pd.Series, col: ColumnContract) -> bool:
    """Evaluate CSV-tolerant dtype compatibility for a single Series."""
    if col.nullable and len(series) > 0 and bool(series.isna().all()):
        return True

    if col.dtype == "string":
        return _is_string_series(series)
    if col.dtype == "int":
        return _is_int_series(series, col.nullable)
    if col.dtype == "float":
        return _is_float_series(series)
    if col.dtype == "date":
        return _is_date_series(series)
    if col.dtype == "bool":
        return bool(pd.api.types.is_bool_dtype(series))
    return False


def validate_schema(df: pd.DataFrame, contract: DataContract) -> SchemaReport:
    """Compare DataFrame columns and dtypes against a DataContract without raising."""
    try:
        df_columns = [str(c) for c in df.columns]
        df_col_set = set(df_columns)
        contract_col_names = [col.name for col in contract.columns]
        contract_col_set = set(contract_col_names)

        missing_columns = [
            name for name in contract_col_names if name not in df_col_set
        ]
        unexpected_columns = [
            name for name in df_columns if name not in contract_col_set
        ]

        dtype_mismatches: list[DtypeMismatch] = []
        for col in contract.columns:
            if col.name not in df_col_set:
                continue
            series = df[col.name]
            if not _is_dtype_compatible(series, col):
                dtype_mismatches.append(
                    DtypeMismatch(
                        column=col.name,
                        expected=col.dtype,
                        actual=str(series.dtype),
                    )
                )

        is_compatible = not missing_columns and not dtype_mismatches
        return SchemaReport(
            missing_columns=missing_columns,
            unexpected_columns=unexpected_columns,
            dtype_mismatches=dtype_mismatches,
            is_compatible=is_compatible,
        )
    except Exception as exc:
        return SchemaReport(
            missing_columns=[],
            unexpected_columns=[],
            dtype_mismatches=[
                DtypeMismatch(
                    column="<schema>",
                    expected="valid DataFrame",
                    actual=f"validation error: {exc}",
                )
            ],
            is_compatible=False,
        )


def enforce(report: SchemaReport, fail_on_drift: bool) -> list[str]:
    """Enforce schema validation report per drift policy, returning drift warnings."""
    errors: list[str] = []

    if report.missing_columns:
        missing = ", ".join(report.missing_columns)
        errors.append(f"Missing required column(s): {missing}")

    if report.dtype_mismatches:
        mismatch_details = ", ".join(
            f"{m.column} (expected {m.expected}, got {m.actual})"
            for m in report.dtype_mismatches
        )
        errors.append(f"Dtype mismatch(es): {mismatch_details}")

    warnings = [f"Unexpected column: {col}" for col in report.unexpected_columns]

    if fail_on_drift and report.unexpected_columns:
        errors.append(
            f"Unexpected column(s) under strict drift policy: "
            f"{', '.join(report.unexpected_columns)}"
        )

    if errors:
        raise SchemaError("; ".join(errors))

    return warnings
