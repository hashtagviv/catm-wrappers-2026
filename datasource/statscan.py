"""Statistics Canada Web Data Service adapters for vectors and tables."""

from decimal import Decimal
import io
from zipfile import BadZipFile, ZipFile

import pandas as pd

from .base import DataSource


FREQUENCY_CODES = {
    1: ("Daily", "D", "Days"),
    2: ("Weekly", "W", "Weeks"),
    4: ("Biweekly", "2W", "2-Week Periods"),
    6: ("Monthly", "M", "Months"),
    7: ("Bimonthly", "2M", "2-Month Periods"),
    9: ("Quarterly", "Q", "Quarters"),
    11: ("Semi-annual", "6M", "6-Month Periods"),
    12: ("Annual", "Y", "Years"),
    13: ("Every 2 years", "2Y", "2-Year Periods"),
    14: ("Every 3 years", "3Y", "3-Year Periods"),
    15: ("Every 4 years", "4Y", "4-Year Periods"),
    16: ("Every 5 years", "5Y", "5-Year Periods"),
    17: ("Every 10 years", "10Y", "10-Year Periods"),
    18: ("Occasional", "Y", "Occasional (Yearly)"),
    19: ("Occasional Quarterly", "Q", "Occasional (Quarterly)"),
    20: ("Occasional Monthly", "M", "Occasional (Monthly)"),
    21: ("Occasional Daily", "D", "Occasional (Daily)"),
}


def _single_identifier(value, name):
    value = str(value).strip()
    if not value:
        raise ValueError(f"{name} cannot be empty.")
    if "," in value:
        raise ValueError(f"Only one {name} can be requested at a time.")
    return value


def _response_payload(response):
    """Return and validate the first WDS envelope from decoded JSON."""
    if not isinstance(response, list) or not response:
        raise TypeError("Statistics Canada response must be a non-empty JSON list.")
    payload = response[0]
    if not isinstance(payload, dict):
        raise TypeError("Statistics Canada response envelope must be a dictionary.")
    return payload


def checkRequestStatsCan(response):
    """Raise when a decoded Statistics Canada WDS response reports failure."""
    payload = _response_payload(response)
    if payload.get("status") != "SUCCESS":
        raise ValueError(f"Statistics Canada API request failed: {payload}")
    object_value = payload.get("object")
    if isinstance(object_value, dict):
        status_code = object_value.get("responseStatusCode")
        if status_code not in (None, 0):
            raise ValueError(f"Statistics Canada API request failed: {object_value}")


def convertFrequencyCode(code):
    """Return ``(description, pandas frequency, index label)`` for a WDS code."""
    try:
        return list(FREQUENCY_CODES[int(code)])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Unsupported Statistics Canada frequency code: {code}") from error


def dataUrlStatsCanVectors(parameters):
    vector_id = _single_identifier(parameters.get("vector_id"), "vector_id").lstrip("vV")
    start_date = parameters.get("start_date", "1900-01-01")
    end_date = parameters.get("end_date", "2025-12-01")
    return (
        "https://www150.statcan.gc.ca/t1/wds/rest/"
        "getDataFromVectorByReferencePeriodRange?"
        f'vectorIds="{vector_id}"&startRefPeriod={start_date}'
        f"&endReferencePeriod={end_date}"
    )


def metadataUrlStatsCanVectors(parameters):
    vector_id = _single_identifier(parameters.get("vector_id"), "vector_id").lstrip("vV")
    return {
        "api_metadata_url": "https://www150.statcan.gc.ca/t1/wds/rest/getSeriesInfoFromVector",
        "body": [{"vectorId": vector_id}],
    }


def normalizeRequestStatsCanVectors(dataResponse, metadataResponse=False):
    checkRequestStatsCan(dataResponse)
    raw_data = _response_payload(dataResponse).get("object", {})
    data_points = raw_data.get("vectorDataPoint", [])
    if not data_points:
        raise ValueError("No vector data points were returned.")

    frequency, pandas_frequency, frequency_unit = convertFrequencyCode(
        data_points[0].get("frequencyCode")
    )
    title = ""
    if metadataResponse:
        checkRequestStatsCan(metadataResponse)
        raw_metadata = _response_payload(metadataResponse).get("object", {})
        title = str(raw_metadata.get("SeriesTitleEn", "")).replace(";", "; ").rstrip()
        title = f"{title} ({frequency})" if title else frequency

    if any(point.get("refPer2", "") for point in data_points):
        raise ValueError("Spanned reference-period vector data is not supported.")

    values = []
    periods = []
    for point in data_points:
        scalar = int(point.get("scalarFactorCode", 0))
        values.append(float(Decimal(str(point["value"])) * (Decimal(10) ** scalar)))
        periods.append(pd.Period(point["refPer"], freq=pandas_frequency))

    series = pd.Series(values, index=periods, name=title)
    series.index.name = frequency_unit
    return series


# Preserve the misspelling used by the original course file.
normalizeRequestStasCanVectors = normalizeRequestStatsCanVectors


def runStatsCanVectors(ds, vector_id, start_date="1900-01-01",
                       end_date="2025-12-01", save=True):
    parameters = {
        "vector_id": vector_id,
        "start_date": start_date,
        "end_date": end_date,
    }
    raw_data = ds.get(ds.dataUrl(parameters))
    ds.checkRequest(raw_data)
    metadata_request = ds.metadataUrl(parameters)
    metadata = ds.post(metadata_request["api_metadata_url"], metadata_request["body"])
    ds.checkRequest(metadata)
    series = ds.normalize(raw_data, metadata)
    if not isinstance(series, ds.dtype):
        raise TypeError(f"normalize must return {ds.dtype}, not {type(series)}")
    if save:
        ds.saveData(series)
    return series


def summarizeSeries(series):
    print(f"Series name: {series.name}")
    print(f"Series index name: {series.index.name}")
    print(f"Series size: {series.size}")
    print(series.head())


def _product_id(parameters):
    product_id = _single_identifier(parameters.get("product_id"), "product_id")
    normalized = product_id.replace("-", "")
    if len(normalized) < 8 or not normalized[:8].isdigit():
        raise ValueError("product_id must contain at least eight digits.")
    return normalized[:8]


def dataUrlStatsCanTable(parameters):
    return (
        "https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/"
        f"{_product_id(parameters)}/en"
    )


def metadataUrlStatsCanTable(parameters):
    return {
        "api_metadata_url": "https://www150.statcan.gc.ca/t1/wds/rest/getCubeMetadata",
        "body": [{"productId": _product_id(parameters)}],
    }


def normalizeRequestStatsCanTable(dataResponse, metadataResponse):
    if not isinstance(dataResponse, bytes):
        raise TypeError("Statistics Canada table data must be ZIP bytes.")
    checkRequestStatsCan(metadataResponse)

    try:
        with ZipFile(io.BytesIO(dataResponse)) as archive:
            csv_files = [
                name for name in archive.namelist()
                if name.lower().endswith(".csv") and "metadata" not in name.lower()
            ]
            if not csv_files:
                raise ValueError("The table ZIP does not contain a data CSV file.")
            with archive.open(csv_files[0]) as file:
                table = pd.read_csv(file, low_memory=False)
    except BadZipFile as error:
        raise ValueError("Statistics Canada returned an invalid table ZIP file.") from error

    metadata = _response_payload(metadataResponse).get("object", {})
    frequency, _, _ = convertFrequencyCode(metadata.get("frequencyCode"))
    title = metadata.get("cubeTitleEn", "Statistics Canada Table")
    table.attrs["name"] = f"{title} ({frequency})"

    required = {"VALUE", "SCALAR_ID"}
    missing = required.difference(table.columns)
    if missing:
        raise ValueError(f"Statistics Canada table is missing columns: {sorted(missing)}")
    values = pd.to_numeric(table["VALUE"], errors="coerce")
    scalar_ids = pd.to_numeric(table["SCALAR_ID"], errors="raise").astype(int)
    table["VALUE"] = values * (10.0 ** scalar_ids)

    drop_columns = [
        "TERMINATED", "SYMBOL", "STATUS", "VECTOR", "COORDINATE",
        "DECIMALS", "UOM_ID", "SCALAR_ID", "SCALAR_FACTOR",
    ]
    table.drop(columns=drop_columns, errors="ignore", inplace=True)
    return table


def runStatsCanTables(ds, product_id, save=True):
    parameters = {"product_id": product_id}
    download_response = ds.get(ds.dataUrl(parameters))
    ds.checkRequest(download_response)
    zip_url = _response_payload(download_response).get("object")
    if not isinstance(zip_url, str) or not zip_url.startswith("http"):
        raise ValueError("Statistics Canada did not return a table download URL.")
    raw_data = ds.get(zip_url, stream=True)

    metadata_request = ds.metadataUrl(parameters)
    metadata = ds.post(metadata_request["api_metadata_url"], metadata_request["body"])
    ds.checkRequest(metadata)
    table = ds.normalize(raw_data, metadata)
    if not isinstance(table, ds.dtype):
        raise TypeError(f"normalize must return {ds.dtype}, not {type(table)}")
    if save:
        ds.saveData(table)
    return table


def summarizeTable(table):
    print(f"Table name: {table.attrs['name']}")
    print(f"Table index name: {table.index.name}")
    print(f"Table size: {table.size}")
    print(table.head())


scVectors = DataSource(
    "Stats Canada Vectors",
    dataUrl=dataUrlStatsCanVectors,
    metadataUrl=metadataUrlStatsCanVectors,
    normalize=normalizeRequestStatsCanVectors,
    checkRequest=checkRequestStatsCan,
    dtype=pd.Series,
)

scTables = DataSource(
    "Stats Canada Tables",
    dataUrl=dataUrlStatsCanTable,
    metadataUrl=metadataUrlStatsCanTable,
    normalize=normalizeRequestStatsCanTable,
    checkRequest=checkRequestStatsCan,
    dtype=pd.DataFrame,
)


__all__ = [
    "checkRequestStatsCan", "convertFrequencyCode",
    "dataUrlStatsCanVectors", "metadataUrlStatsCanVectors",
    "normalizeRequestStatsCanVectors", "normalizeRequestStasCanVectors",
    "runStatsCanVectors", "summarizeSeries", "scVectors",
    "dataUrlStatsCanTable", "metadataUrlStatsCanTable",
    "normalizeRequestStatsCanTable", "runStatsCanTables",
    "summarizeTable", "scTables",
]
