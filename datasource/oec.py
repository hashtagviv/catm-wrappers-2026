"""Observatory of Economic Complexity (OEC) Trade API v2 adapter."""

import os
from urllib.parse import urlencode

import pandas as pd

from .base import DataSource


def _list_parameter(values, name):
    if isinstance(values, str):
        values = [values]
    elif not isinstance(values, (list, tuple)):
        raise TypeError(f"{name} must be a string, list, or tuple.")
    cleaned = [str(value).strip() for value in values if str(value).strip()]
    if not cleaned:
        raise ValueError(f"{name} cannot be empty.")
    return ",".join(cleaned)


def _member_filters(filters, name):
    if not filters:
        return None
    if isinstance(filters, str):
        return filters
    if not isinstance(filters, dict):
        raise TypeError(f"{name} must be a dictionary or string.")
    return ";".join(
        f"{level}:{_list_parameter(members, str(level))}"
        for level, members in filters.items()
    )


def _optional(value, name):
    if value in (None, False, ""):
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (list, tuple)):
        return _list_parameter(value, name)
    return str(value)


def dataUrlOEC(parameters):
    if not isinstance(parameters, dict):
        raise TypeError("parameters must be a dictionary.")
    cube = parameters.get("cube")
    if not isinstance(cube, str) or not cube.strip():
        raise ValueError("cube is required and must be a non-empty string.")

    query = {
        "cube": cube.strip(),
        "drilldowns": _list_parameter(parameters.get("drilldowns"), "drilldowns"),
        "measures": _list_parameter(parameters.get("measures"), "measures"),
    }
    for name in ("include", "exclude"):
        value = _member_filters(parameters.get(name), name)
        if value:
            query[name] = value
    parents = parameters.get("parents", False)
    if parents is True:
        query["parents"] = "true"
    elif parents not in (None, False, ""):
        query["parents"] = _optional(parents, "parents")
    for name in ("filters", "ranking", "sort", "top", "time"):
        value = _optional(parameters.get(name), name)
        if value:
            query[name] = value

    limit = parameters.get("limit")
    offset = parameters.get("offset", 0)
    if limit not in (None, False, ""):
        limit, offset = int(limit), int(offset)
        if limit <= 0 or offset < 0:
            raise ValueError("limit must be positive and offset cannot be negative.")
        query["limit"] = f"{limit},{offset}"
    elif offset not in (None, False, 0, "0"):
        raise ValueError("Cannot set offset without limit.")

    token = parameters.get("token") or os.getenv("OEC_API_KEY")
    if token:
        query["token"] = str(token)
    return "https://api-v2.oec.world/tesseract/data.jsonrecords?" + urlencode(query, safe=",:;+")


def metadataUrlOEC(parameters):
    if not isinstance(parameters, dict):
        raise TypeError("parameters must be a dictionary.")
    cube = parameters.get("cube")
    if not isinstance(cube, str) or not cube.strip():
        raise ValueError("cube is required and must be a non-empty string.")
    url = f"https://api-v2.oec.world/tesseract/cubes/{cube.strip()}"
    token = parameters.get("token") or os.getenv("OEC_API_KEY")
    return url + ("?" + urlencode({"token": token}) if token else "")


def checkRequestOEC(response):
    if not isinstance(response, dict):
        raise TypeError("Expected the decoded OEC response to be a dictionary.")
    if response.get("error"):
        detail = response.get("detail") or response.get("message") or response["error"]
        raise ValueError(f"OEC API request failed: {detail}")


def normalizeRequestOEC(dataResponse, metadataResponse=False):
    if not isinstance(dataResponse, dict):
        raise TypeError("dataResponse must be a dictionary.")
    if not isinstance(dataResponse.get("data"), list):
        raise ValueError("OEC response must contain a list in its data field.")
    table = pd.DataFrame(dataResponse["data"])
    ordered = [c for c in dataResponse.get("columns", []) if c in table.columns]
    table = table[ordered + [c for c in table.columns if c not in ordered]]
    annotations = dataResponse.get("annotations", {})
    if isinstance(metadataResponse, dict):
        annotations = metadataResponse.get("annotations", annotations)
        table.attrs["cube"] = metadataResponse.get("name", "")
        table.attrs["cube_caption"] = metadataResponse.get("caption", "")
    table.attrs.update({
        "name": annotations.get("table") or annotations.get("dataset_name") or "OEC_Trade_Data",
        "annotations": annotations,
        "page": dataResponse.get("page", {}),
        "columns": dataResponse.get("columns", list(table.columns)),
    })
    return table


def runOECTrade(ds, parameters, save=True):
    raw_data = ds.get(ds.dataUrl(parameters))
    ds.checkRequest(raw_data)
    metadata_request = ds.metadataUrl(parameters)
    metadata = ds.get(metadata_request) if metadata_request else False
    if metadata:
        ds.checkRequest(metadata)
    table = ds.normalize(raw_data, metadata)
    if not isinstance(table, ds.dtype):
        raise TypeError(f"normalize must return {ds.dtype}, not {type(table)}")
    if save:
        ds.saveData(table)
    return table


oecTrade = DataSource(
    "OEC Trade",
    dataUrl=dataUrlOEC,
    metadataUrl=metadataUrlOEC,
    normalize=normalizeRequestOEC,
    checkRequest=checkRequestOEC,
    dtype=pd.DataFrame,
)
