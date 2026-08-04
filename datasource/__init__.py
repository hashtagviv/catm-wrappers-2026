"""Reusable API data-source adapters."""

from .base import DataSource
from .oec import (
    checkRequestOEC,
    dataUrlOEC,
    metadataUrlOEC,
    normalizeRequestOEC,
    oecTrade,
    runOECTrade,
)
from .statscan import scTables, scVectors, runStatsCanTables, runStatsCanVectors

__all__ = [
    "DataSource",
    "checkRequestOEC",
    "dataUrlOEC",
    "metadataUrlOEC",
    "normalizeRequestOEC",
    "oecTrade",
    "runOECTrade",
    "scTables",
    "scVectors",
    "runStatsCanTables",
    "runStatsCanVectors",
]
