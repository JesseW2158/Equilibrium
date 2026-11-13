"""Smoke test: the package imports and reports its version."""

import equilibrium_analysis


def test_version() -> None:
    assert equilibrium_analysis.__version__ == "0.1.0"
