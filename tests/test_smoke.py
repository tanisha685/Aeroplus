"""Smoke tests for the Aeroplus package scaffold."""

import airline_pipeline


def test_package_import() -> None:
    """Verify the top-level package can be imported."""
    assert airline_pipeline.__doc__ is not None
