"""Tests for pipeline configuration loading and validation."""

from pathlib import Path

import pytest

from airline_pipeline.config.settings import load_settings
from airline_pipeline.utils.exceptions import ConfigError


def test_load_settings_defaults() -> None:
    """Default configuration loads cleanly from configs/pipeline.yaml."""
    settings = load_settings(Path("configs/pipeline.yaml"))

    assert settings.storage.backend == "local"
    assert settings.storage.base_path == "data"
    assert settings.storage.bucket is None
    assert settings.storage.endpoint_url is None
    assert settings.storage.prefix == ""

    assert settings.paths.source_dir == "source"
    assert settings.paths.raw == "raw"
    assert settings.paths.quarantine == "quarantine"
    assert settings.paths.curated == "curated"
    assert settings.paths.meta == "meta"

    assert settings.pipeline.chunk_size == 50_000
    assert settings.pipeline.fail_on_schema_drift is True
    assert settings.thresholds.max_quarantine_pct == 5.0


def test_load_settings_env_override_nested(monkeypatch: pytest.MonkeyPatch) -> None:
    """AIRLINE_ environment variables with __ override nested YAML fields."""
    monkeypatch.setenv("AIRLINE_STORAGE__BACKEND", "s3")
    monkeypatch.setenv("AIRLINE_STORAGE__BUCKET", "aeroplus-prod")
    monkeypatch.setenv("AIRLINE_PIPELINE__CHUNK_SIZE", "10000")
    monkeypatch.setenv("AIRLINE_THRESHOLDS__MAX_QUARANTINE_PCT", "2.5")

    settings = load_settings(Path("configs/pipeline.yaml"))

    assert settings.storage.backend == "s3"
    assert settings.storage.bucket == "aeroplus-prod"
    assert settings.storage.base_path == "data"
    assert settings.pipeline.chunk_size == 10_000
    assert settings.pipeline.fail_on_schema_drift is True
    assert settings.thresholds.max_quarantine_pct == 2.5


def test_load_settings_invalid_config_raises_config_error(tmp_path: Path) -> None:
    """Invalid field values raise ConfigError with a field-level message."""
    bad_config = tmp_path / "bad.yaml"
    bad_config.write_text(
        "storage:\n  backend: ftp\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as exc_info:
        load_settings(bad_config)

    message = str(exc_info.value)
    assert "storage.backend" in message
    assert "local" in message and "s3" in message


def test_load_settings_missing_file_raises_config_error(tmp_path: Path) -> None:
    """Missing configuration file raises ConfigError."""
    missing_path = tmp_path / "does_not_exist.yaml"

    with pytest.raises(ConfigError) as exc_info:
        load_settings(missing_path)

    assert "not found" in str(exc_info.value).lower()
