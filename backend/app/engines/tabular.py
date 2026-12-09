import csv
import json
import math
import re
import sqlite3
import zipfile
from collections import Counter
from contextlib import closing, contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from ipaddress import IPv4Address, IPv4Interface, IPv4Network, IPv6Address, IPv6Interface, IPv6Network
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Iterable
from uuid import UUID

import ijson
from openpyxl import load_workbook

from app.core.config import settings

max_columns = 512
max_cell = 256 * 1024
csv.field_size_limit(max_cell)
def noop(_count):
    return None


class DataError(ValueError):
    """A dataset or processing configuration error safe to return to the user."""


def missing(value) -> bool:
    return value is None or isinstance(value, str) and not value.strip()


def json_value(value):
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (UUID, timedelta, IPv4Address, IPv6Address, IPv4Network, IPv6Network,
                          IPv4Interface, IPv6Interface)):
        return str(value)
    if isinstance(value, (bytes, memoryview)):
        return bytes(value).hex()
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, default=json_value, ensure_ascii=False, allow_nan=False)
    return value


def canonical(value, *, sort_keys=True) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=sort_keys, allow_nan=False)


def header(items) -> list[str]:
    names = [str(value).strip() if value is not None else "" for value in items]
    if not names or len(names) > max_columns:
        raise DataError(f"A dataset must have between 1 and {max_columns} columns")
    if any(not name or len(name) > 200 or "\x00" in name for name in names):
        raise DataError("Column names must be nonempty and at most 200 characters")
    if len(set(names)) != len(names):
        raise DataError("Duplicate column names are unsupported")
    return names


def checked(row):
    if not isinstance(row, dict):
        raise DataError("Each record must be an object")
    if row:
        names = header(row)
        row = {name: json_value(value) for name, value in zip(names, row.values())}
        if any(isinstance(value, str) and (len(value) > max_cell or "\x00" in value) for value in row.values()):
            raise DataError("A cell exceeds the supported size or contains a null byte")
        return row
    return {}


def lines(rows, names):
    for row in rows:
        if not row or all(value is None for value in row):
            continue
        if len(row) > len(names):
            raise DataError("A record has more values than the header")
        yield checked(dict(zip(names, row)))


def json_records(stream):
    for value in iter(lambda: stream.read(1), b""):
        if value not in b" \n\r\t":
            if value != b"[":
                raise DataError("JSON datasets must contain an array of record objects")
            break
    else:
        raise DataError("JSON dataset is empty")
    stream.seek(0)
    for row in ijson.items(stream, "item", use_float=True):
        yield checked(row)


def xlsx_rows(sheet):
    for values in sheet.iter_rows(values_only=True):
        end = len(values)
        while end and values[end - 1] is None:
            end -= 1
        yield values[:end]


@contextmanager
def read_table(path: Path, format: str):
    try:
        if format == "csv":
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                sample = stream.read(8192)
                if not sample or "\x00" in sample:
                    raise DataError("CSV file is empty or invalid")
                stream.seek(0)
                try:
                    delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
                except csv.Error:
                    delimiter = ","
                reader = csv.reader(stream, delimiter=delimiter, strict=True)
                names = header(next(reader, []))
                yield names, lines(reader, names)
        elif format == "xlsx":
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if (len(entries) > 10000
                        or sum(info.file_size for info in entries) > settings().max_expanded_mb * 1024**2
                        or any(info.flag_bits & 1 for info in entries)):
                    raise DataError("Workbook exceeds decompression limits")
                if "[Content_Types].xml" not in archive.namelist() or "xl/workbook.xml" not in archive.namelist():
                    raise DataError("Invalid XLSX workbook")
                if any(info.filename == "xl/sharedStrings.xml" and info.file_size > 32 * 1024**2 for info in entries):
                    raise DataError("Workbook shared strings exceed the supported size")
            with path.open("rb") as stream:
                workbook = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
                try:
                    sheet = workbook.worksheets[0]
                    sheet.reset_dimensions()
                    rows = xlsx_rows(sheet)
                    names = header(next(rows, ()))
                    yield names, lines(rows, names)
                finally:
                    workbook.close()
        elif format == "json":
            with path.open("rb") as stream:
                yield [], json_records(stream)
        else:
            raise DataError("Unsupported dataset format")
    except (csv.Error, UnicodeError, ijson.JSONError, zipfile.BadZipFile, KeyError) as exc:
        raise DataError(f"The file is not a valid {format.upper()} dataset") from exc


def value_type(value) -> str:
    if missing(value):
        return "empty"
    if isinstance(value, bool) or isinstance(value, str) and value.strip().lower() in {"true", "false"}:
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"[+-]?(0|[1-9]\d*)", text):
            return "integer"
        if re.fullmatch(r"[+-]?(?:\d*\.\d+|\d+\.)(?:[eE][+-]?\d+)?|[+-]?\d+[eE][+-]?\d+", text):
            try:
                if math.isfinite(float(text)):
                    return "number"
            except ValueError:
                pass
        try:
            if "T" in text or " " in text:
                datetime.fromisoformat(text)
                return "datetime"
            date.fromisoformat(text)
            return "date"
        except ValueError:
            pass
    return "string"


def inferred(types: Counter) -> str:
    if not types:
        return "empty"
    if len(types) == 1:
        return next(iter(types))
    if types.keys() <= {"integer", "number"}:
        return "number"
    if types.keys() <= {"date", "datetime"}:
        return "datetime"
    return "string" if types.keys() == {"string"} else "mixed"


@contextmanager
def scratch():
    with TemporaryDirectory(prefix="dataforge-sql-") as temporary:
        with closing(sqlite3.connect(Path(temporary) / "stream.sqlite3")) as db:
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("PRAGMA temp_store=FILE")
            yield db


def percentage(part: int, total: int) -> float:
    return round(100 * part / total, 2) if total else 100.0


def profile(path: Path, format: str, check: Callable = noop):
    with scratch() as db, read_table(path, format) as (initial, rows):
        db.execute("CREATE TABLE seen (field TEXT, value TEXT, PRIMARY KEY (field, value)) WITHOUT ROWID")
        types = {name: Counter() for name in initial}
        records, duplicates = 0, 0
        for records, row in enumerate(rows, 1):
            new = db.execute(
                "INSERT OR IGNORE INTO seen VALUES (?,?)", ("", canonical(row))
            ).rowcount
            duplicates += 1 - new
            distinct = []
            for name, value in row.items():
                counter = types.setdefault(name, Counter())
                if len(types) > max_columns:
                    raise DataError(f"A dataset may have at most {max_columns} columns")
                kind = value_type(value)
                if kind != "empty":
                    counter[kind] += 1
                    distinct.append((name, canonical(value)))
            db.executemany("INSERT OR IGNORE INTO seen VALUES (?,?)", distinct)
            if records % 1000 == 0:
                check(records)
        counts = dict(db.execute("SELECT field, COUNT(*) FROM seen WHERE field != '' GROUP BY field"))
    columns = [{
        "name": name, "position": position, "data_type": inferred(count),
        "missing_count": records - sum(count.values()), "distinct_count": counts.get(name, 0),
    } for position, (name, count) in enumerate(types.items())]
    total = records * len(columns)
    filled = sum(sum(counter.values()) for counter in types.values())
    consistent = 0
    for counter in types.values():
        compatible = inferred(counter) != "mixed"
        consistent += sum(counter.values()) if compatible else max(counter.values(), default=0)
    metrics = {
        "duplicate_count": duplicates, "completeness": percentage(filled, total),
        "uniqueness": percentage(records - duplicates, records),
        "consistency": percentage(consistent, filled), "accuracy": None,
    }
    return records, columns, metrics


def write_json(path: Path, rows: Iterable[dict], check: Callable = noop) -> int:
    limit = settings().max_expanded_mb * 1024**2
    count, size = 0, 2
    with path.open("wb") as stream:
        stream.write(b"[")
        for count, row in enumerate(rows, 1):
            encoded = canonical(checked(row), sort_keys=False).encode()
            size += len(encoded) + 1
            if size > limit:
                raise DataError("Processed data exceeds the configured size limit")
            if count > 1:
                stream.write(b",\n")
            stream.write(encoded)
            if count % 1000 == 0:
                check(count)
        stream.write(b"]")
    return count


def csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        if value_type(value) not in {"integer", "number"}:
            return "'" + value
    return value
