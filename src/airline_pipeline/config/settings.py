"""Pipeline configuration models and YAML/environment loader."""

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    SettingsError,
)

from airline_pipeline.utils.exceptions import ConfigError


class StorageSettings(BaseModel):
    """Storage backend configuration."""

    model_config = ConfigDict(extra="forbid")

    backend: Literal["local", "s3"] = "local"
    base_path: str = "data"
    bucket: str | None = None
    endpoint_url: str | None = None
    prefix: str = ""


class PathsSettings(BaseModel):
    """Data zone paths relative to storage.base_path."""

    model_config = ConfigDict(extra="forbid")

    source_dir: str = "source"
    raw: str = "raw"
    quarantine: str = "quarantine"
    curated: str = "curated"
    meta: str = "meta"


class PipelineSettings(BaseModel):
    """Execution behavior settings for the pipeline."""

    model_config = ConfigDict(extra="forbid")

    chunk_size: int = Field(default=50_000, gt=0)
    fail_on_schema_drift: bool = True


class ThresholdsSettings(BaseModel):
    """Data quality threshold settings."""

    model_config = ConfigDict(extra="forbid")

    max_quarantine_pct: float = Field(default=5.0, ge=0.0, le=100.0)


class Settings(BaseSettings):
    """Top-level Aeroplus pipeline settings with AIRLINE_ env overrides."""

    model_config = SettingsConfigDict(
        env_prefix="AIRLINE_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    storage: StorageSettings = Field(default_factory=StorageSettings)
    paths: PathsSettings = Field(default_factory=PathsSettings)
    pipeline: PipelineSettings = Field(default_factory=PipelineSettings)
    thresholds: ThresholdsSettings = Field(default_factory=ThresholdsSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Prioritize environment variable overrides over YAML init values."""
        return (env_settings, init_settings)


def _format_validation_error(exc: ValidationError) -> str:
    """Format Pydantic validation errors into a readable field-level summary."""
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(segment) for segment in err["loc"]) or "<root>"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


def load_settings(path: str | Path = Path("configs/pipeline.yaml")) -> Settings:
    """Load and validate pipeline settings from YAML with AIRLINE_ env overrides."""
    config_path = Path(path)
    if not config_path.is_file():
        raise ConfigError(f"Configuration file not found: '{config_path}'.")

    try:
        raw_content = config_path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw_content)
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(
            f"Failed to read or parse configuration file '{config_path}': {exc}"
        ) from None

    if not isinstance(data, dict):
        raise ConfigError(
            f"Invalid configuration in '{config_path}': expected a YAML mapping."
        )

    try:
        return Settings(**data)
    except ValidationError as exc:
        raise ConfigError(
            f"Invalid configuration in '{config_path}': {_format_validation_error(exc)}"
        ) from None
    except SettingsError as exc:
        raise ConfigError(
            f"Invalid environment configuration override: {exc}"
        ) from None
