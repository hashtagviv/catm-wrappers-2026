"""Backward-compatible imports for notebooks using the old module name.

New code should import from ``datasource.base`` or ``datasource.oec``.

Run this file directly to make a small example OEC API request::

    python DataSource.py
"""

from datasource.base import DataSource
from datasource.oec import (
    checkRequestOEC,
    dataUrlOEC,
    metadataUrlOEC,
    normalizeRequestOEC,
    oecTrade,
    runOECTrade,
)
from datasource.statscan import (
    runStatsCanTables,
    runStatsCanVectors,
    scTables,
    scVectors,
)

__all__ = [
    "DataSource",
    "checkRequestOEC",
    "dataUrlOEC",
    "metadataUrlOEC",
    "normalizeRequestOEC",
    "oecTrade",
    "runOECTrade",
    "runStatsCanTables",
    "runStatsCanVectors",
    "scTables",
    "scVectors",
]


def main():
    """Fetch and display a small OEC trade dataset."""
    parameters = {
        "cube": "trade_i_baci_a_22",
        "drilldowns": ["Exporter Country", "Year"],
        "measures": ["Trade Value"],
        "include": {"Year": [2024]},
        "limit": 10,
        "offset": 0,
    }

    print("Requesting OEC trade data...")
    data = runOECTrade(oecTrade, parameters, save=False)
    print(data.to_string(index=False))
    print(f"\nReturned {len(data)} rows.")
    return data


if __name__ == "__main__":
    main()
