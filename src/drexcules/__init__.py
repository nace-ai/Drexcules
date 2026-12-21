"""Drexcules: an agent harness whose loop is run by System 1, a fast decision model. System 2 only generates."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("drexcules")
except PackageNotFoundError:  # Running directly from a source checkout with PYTHONPATH=src.
    import tomllib
    from pathlib import Path

    __version__ = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text())["project"][
        "version"
    ]
