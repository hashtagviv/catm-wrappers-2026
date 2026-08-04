"""API-independent data fetching, caching, and CSV persistence."""

from pathlib import Path
import csv
import hashlib
import json
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import pandas as pd
import requests


class DataSource:
    """Represent an API using injected URL, validation, and normalization functions."""

    catm = "CATM_"

    @staticmethod
    def makeCacheKey(url):
        if not isinstance(url, str):
            raise TypeError("The url argument must be a string.")

        parsed = urlparse(url)
        query = []
        for key, value in parse_qsl(parsed.query, keep_blank_values=True):
            if key.lower() == "token":
                digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12] if value else "blank"
                value = f"redacted_{digest}"
            query.append((key, value))

        normalized_url = urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(query, doseq=True, safe=",:;+"),
            "",
        ))
        return (normalized_url.replace("/", "-").replace(":", "")
                .replace("?", "_").replace("&", "_").replace("=", "-")
                .replace("%", ""))

    def __init__(self, name, dataUrl, metadataUrl, normalize,
                 checkRequest=False, dtype=pd.DataFrame, data_folder=False):
        if not isinstance(name, str):
            raise ValueError("The name argument must be a string.")
        self.name = name.replace(" ", "_")

        if dtype not in (pd.DataFrame, pd.Series):
            raise ValueError("dtype must be pandas DataFrame or Series.")
        self.dtype = dtype

        for value, label in ((dataUrl, "dataUrl"), (metadataUrl, "metadataUrl"),
                             (normalize, "normalize")):
            if not callable(value):
                raise ValueError(f"The {label} argument must be a function.")
        if checkRequest and not callable(checkRequest):
            raise ValueError("The checkRequest argument must be a function.")

        self._dataUrl = dataUrl
        self._metadataUrl = metadataUrl
        self._normalize = normalize
        self._checkRequest = checkRequest or None

        root = Path(data_folder) if data_folder else Path(__file__).resolve().parent.parent
        self.data_folder = root / self.name
        self.data_folder.mkdir(parents=True, exist_ok=True)
        self.cache_folder = self.data_folder / "Cache"
        self.cache_folder.mkdir(exist_ok=True)

        self.dataLibrary = {}
        for file in self.data_folder.iterdir():
            if file.name.startswith(self.catm) and file.suffix == ".csv":
                if "_D" in file.name:
                    self.dataLibrary[file.name] = pd.DataFrame
                elif "_S" in file.name:
                    self.dataLibrary[file.name] = pd.Series

        self.APICache = {}
        for file in self.cache_folder.iterdir():
            if not file.name.startswith(self.catm):
                continue
            if file.suffix in (".json", ".zip"):
                key = file.stem[len(self.catm):]
            elif file.suffix == "":
                key = file.name[len(self.catm):]
            else:
                continue
            self.APICache[key] = file

    def dataUrl(self, parameters):
        if not isinstance(parameters, dict):
            raise TypeError("The parameters argument must be a dictionary.")
        return self._dataUrl(parameters)

    def metadataUrl(self, parameters):
        if not isinstance(parameters, dict):
            raise TypeError("The parameters argument must be a dictionary.")
        return self._metadataUrl(parameters)

    def saveToCache(self, url, response):
        key = self.makeCacheKey(url)
        path = self.cache_folder / f"{self.catm}{key}"
        if isinstance(response, (dict, list)):
            path = path.with_suffix(".json")
            with path.open("w", encoding="utf-8") as file:
                json.dump(response, file)
        elif isinstance(response, bytes):
            path = path.with_suffix(".zip")
            with path.open("wb") as file:
                file.write(response)
        else:
            raise TypeError("response must be a JSON object, JSON array, or bytes.")
        self.APICache[key] = path

    def loadFromCache(self, key):
        path = self.APICache[key]
        if path.suffix in ("", ".zip"):
            return path.read_bytes()
        if path.suffix == ".json":
            with path.open("r", encoding="utf-8") as file:
                return json.load(file)
        raise ValueError(f"Unsupported cache file type: {path.suffix}")

    def get(self, url, stream=False, timeout=120):
        key = self.makeCacheKey(url)
        if key in self.APICache:
            return self.loadFromCache(key)

        response = requests.get(url, stream=stream, timeout=timeout)
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "")
        if "application/json" in content_type:
            payload = response.json()
        elif "application/zip" in content_type:
            payload = response.content
        else:
            raise ValueError(f"Unsupported content type for caching: {content_type}")
        self.saveToCache(url, payload)
        return payload

    def post(self, url, body, timeout=30):
        response = requests.post(url, json=body, timeout=timeout)
        response.raise_for_status()
        return response.json()

    def checkRequest(self, response):
        if self._checkRequest:
            self._checkRequest(response)

    def normalize(self, rawData, metadata=False):
        return self._normalize(rawData, metadata)

    def saveData(self, data):
        if isinstance(data, pd.DataFrame):
            table_name = data.attrs["name"].replace(" ", "_")
            file_name = f"{self.catm}{table_name}_D.csv"
            with (self.data_folder / file_name).open("w", newline="") as file:
                file.write(f"{table_name}\n")
                data.to_csv(file)
            self.dataLibrary[file_name] = pd.DataFrame
        elif isinstance(data, pd.Series):
            file_name = f"{self.catm}{data.name.replace(' ', '_')}_S.csv"
            data.to_csv(self.data_folder / file_name)
            self.dataLibrary[file_name] = pd.Series
        else:
            raise ValueError("data must be a pandas DataFrame or Series.")

    def loadData(self, file_title):
        prefix = f"{self.catm}{file_title}"
        if f"{prefix}_D.csv" in self.dataLibrary:
            path = self.data_folder / f"{prefix}_D.csv"
            table = pd.read_csv(path, skiprows=1, converters={0: str})
            index_column = table.columns[0]
            table = table.set_index(index_column)
            if str(index_column).startswith("Unnamed"):
                table.index.name = None
            with path.open("r", newline="") as file:
                table.attrs["name"] = next(csv.reader(file))[0]
            return table
        if f"{prefix}_S.csv" in self.dataLibrary:
            frame = pd.read_csv(self.data_folder / f"{prefix}_S.csv", converters={0: str})
            index_column = frame.columns[0]
            frame = frame.set_index(index_column)
            if str(index_column).startswith("Unnamed"):
                frame.index.name = None
            return frame.squeeze("columns")
        raise ValueError("The file could not be found in the Data Library.")

    def printSavedData(self):
        print(f"Here is a list of all the CSV files in {self.data_folder.name}:")
        files = [f for f in self.data_folder.iterdir()
                 if f.name.startswith(self.catm) and f.suffix == ".csv"]
        for number, file in enumerate(files, start=1):
            print(f"{number}. {file.name[5:-6]}")
