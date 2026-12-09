import json
import re
from datetime import date, datetime
from itertools import groupby

from pydantic import Field

from app.engines.expressions import Expression, numeric
from app.engines.tabular import DataError, canonical, header, missing, scratch, value_type
from app.schemas import Input

cleaning = {
    "deduplicate", "missing", "trim", "standardize", "convert", "normalize_date",
    "remove_special", "replace", "filter", "drop",
}
transformation = {
    "rename", "calculate", "filter", "sort", "group", "join", "merge", "split", "convert",
}


class Operation(Input):
    type: str = Field(min_length=1, max_length=32)
    config: dict = Field(default_factory=dict)


def text(config, name, limit=200):
    value = config.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise DataError(f"{name} must be nonempty text of at most {limit} characters")
    return value


def names(config, key):
    values = config.get(key)
    if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
        raise DataError(f"{key} must be a list of column names")
    return header(values)


def operation_config(item, columns=None):
    kind, config = item.type, item.config
    if kind not in cleaning | transformation:
        raise DataError(f"Unsupported operation: {kind}")
    selected = []
    if kind in {"deduplicate", "missing", "trim", "standardize", "remove_special", "drop", "sort", "merge"}:
        selected = names(config, "columns") if "columns" in config else list(columns or [])
        if kind in {"drop", "sort", "merge"} and "columns" not in config:
            raise DataError("Select columns for this operation")
    if kind in {"rename", "convert", "normalize_date", "replace", "split"}:
        selected = [text(config, "column")]
    if kind in {"rename", "calculate", "merge"}:
        target = text(config, "target")
        if columns is not None and target in columns:
            raise DataError(f"Output column already exists: {target!r}")
    if kind in {"filter", "calculate"}:
        Expression(config.get("expression"), columns)
    if kind == "missing" and config.get("strategy") not in {"fill", "drop"}:
        raise DataError("Select fill or drop for missing values")
    if kind == "standardize" and config.get("case") not in {"upper", "lower", "title"}:
        raise DataError("Select upper, lower, or title case")
    if kind == "convert" and config.get("type") not in {"integer", "number", "string", "boolean", "date", "datetime"}:
        raise DataError("Unsupported output type")
    if kind == "normalize_date" and ("format" in config and not isinstance(config["format"], str)):
        raise DataError("Date format must be text")
    if kind in {"merge", "split"}:
        separator = config.get("separator", " ")
        if not isinstance(separator, str) or not 1 <= len(separator) <= 40:
            raise DataError("Specify a separator between 1 and 40 characters")
    if kind == "split":
        targets = names(config, "targets")
        if columns is not None and set(targets) & set(columns):
            raise DataError("Split output columns already exist")
    if kind == "group":
        selected = names(config, "columns")
        specs = config.get("aggregations")
        if not isinstance(specs, list) or not 1 <= len(specs) <= 32:
            raise DataError("Select one or more aggregations")
        targets = []
        for spec in specs:
            if not isinstance(spec, dict) or spec.get("function") not in {"count", "sum", "avg", "min", "max"}:
                raise DataError("Unsupported aggregation")
            if spec.get("function") != "count" or spec.get("column"):
                selected.append(text(spec, "column"))
            targets.append(text(spec, "target"))
        header([*config["columns"], *targets])
    if kind == "join":
        from uuid import UUID
        try:
            UUID(text(config, "dataset_id"))
        except ValueError as exc:
            raise DataError("A valid join dataset is required") from exc
        selected = [text(config, "left_on")]
        text(config, "right_on")
        if config.get("how", "inner") not in {"inner", "left"}:
            raise DataError("Use an inner or left join")
    if columns is not None:
        unknown = set(selected).difference(columns)
        if unknown:
            raise DataError(f"Unknown column: {sorted(unknown)[0]!r}")
        if kind == "drop" and set(selected) == set(columns):
            raise DataError("The operation must retain at least one column")
    return selected


def converted(value, target):
    if missing(value):
        return None
    if target == "string":
        return str(value)
    if target == "number":
        return float(numeric(value))
    if target == "integer":
        result = numeric(value)
        if int(result) != result:
            raise DataError("A fractional value cannot be converted to an integer")
        return int(result)
    if target == "boolean":
        label = str(value).strip().lower()
        if label in {"true", "false", "1", "0", "yes", "no"}:
            return label in {"true", "1", "yes"}
        raise DataError("Expected a boolean value")
    try:
        return (date if target == "date" else datetime).fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise DataError(f"Expected an ISO {target} value") from exc


def group_rows(rows, keys, specs, check):
    with scratch() as db:
        db.execute("CREATE TABLE rows (key TEXT, item TEXT)")
        for count, row in enumerate(rows, 1):
            key = canonical([row.get(name) for name in keys])
            db.execute("INSERT INTO rows VALUES (?, ?)", (key, canonical(row, sort_keys=False)))
            if count % 1000 == 0:
                check(count)
        for key, members in groupby(db.execute("SELECT key,item FROM rows ORDER BY key"), lambda pair: pair[0]):
            totals = [[0, 0, None, None] for _ in specs]
            for _, item in members:
                row = json.loads(item)
                for (spec, values) in zip(specs, totals):
                    raw = row.get(spec["column"]) if spec.get("column") else 1
                    if missing(raw):
                        continue
                    values[0] += 1
                    if spec["function"] == "count":
                        continue
                    value = numeric(raw)
                    values[1] += value
                    values[2] = value if values[2] is None else min(values[2], value)
                    values[3] = value if values[3] is None else max(values[3], value)
            result = dict(zip(keys, json.loads(key)))
            for spec, values in zip(specs, totals):
                count, total, low, high = values
                result[spec["target"]] = {
                    "count": count, "sum": total, "avg": total / count if count else None,
                    "min": low, "max": high,
                }[spec["function"]]
            yield result


def sort_rows(rows, keys, descending, check):
    with scratch() as db:
        placeholders = ",".join("?" for _ in range(len(keys) + 1))
        expressions = [f"key_{index}" for index in range(len(keys))]
        db.execute(f"CREATE TABLE rows (item TEXT, {', '.join(expressions)})")
        for count, row in enumerate(rows, 1):
            values = [row.get(key) for key in keys]
            values = [float(numeric(value)) if value_type(value) in {"integer", "number"} else value for value in values]
            db.execute(f"INSERT INTO rows VALUES ({placeholders})", [canonical(row, sort_keys=False), *values])
            if count % 1000 == 0:
                check(count)
        direction = " DESC" if descending else " ASC"
        order = ", ".join(f"{key}{direction}" for key in expressions)
        for (item,) in db.execute(f"SELECT item FROM rows ORDER BY {order}, rowid"):
            yield json.loads(item)


def join_rows(rows, columns, config, lookup, check):
    if lookup is None:
        raise DataError("Join dataset is unavailable")
    with scratch() as db, lookup(config["dataset_id"]) as (right_columns, right_rows):
        right_key = config["right_on"]
        if right_key not in right_columns:
            raise DataError("Join key is missing from the right dataset")
        taken = set(columns)
        mapping = {}
        for key in right_columns:
            target = key
            while target in taken:
                target += "_right"
            taken.add(target)
            mapping[key] = target
        header(list(taken))
        db.execute("CREATE TABLE rows (key TEXT, item TEXT)")
        for count, row in enumerate(right_rows, 1):
            if not missing(row.get(right_key)):
                db.execute("INSERT INTO rows VALUES (?, ?)", (canonical(row[right_key]), canonical(row, sort_keys=False)))
            if count % 1000 == 0:
                check(count)
        db.execute("CREATE INDEX join_key ON rows(key)")
        for count, row in enumerate(rows, 1):
            left = row.get(config["left_on"])
            matched = False
            if not missing(left):
                for (item,) in db.execute("SELECT item FROM rows WHERE key = ?", (canonical(left),)):
                    matched = True
                    values = json.loads(item)
                    yield {**row, **{target: values.get(source) for source, target in mapping.items()}}
            if not matched and config.get("how") == "left":
                yield {**row, **dict.fromkeys(mapping.values())}
            if count % 1000 == 0:
                check(count)


def transform(rows, columns, operation, check, lookup=None):
    kind, config = operation.type, operation.config
    selected = operation_config(operation, columns)
    if kind == "sort":
        yield from sort_rows(rows, selected, config.get("descending", False), check)
    elif kind == "group":
        yield from group_rows(rows, config["columns"], config["aggregations"], check)
    elif kind == "join":
        yield from join_rows(rows, columns, config, lookup, check)
    elif kind == "deduplicate":
        with scratch() as db:
            db.execute("CREATE TABLE seen (key TEXT PRIMARY KEY) WITHOUT ROWID")
            for count, row in enumerate(rows, 1):
                key = canonical([row.get(name) for name in selected])
                if db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (key,)).rowcount:
                    yield row
                if count % 1000 == 0:
                    check(count)
    else:
        expression = Expression(config["expression"], columns) if kind in {"filter", "calculate"} else None
        for count, row in enumerate(rows, 1):
            result = change_row(row, selected, operation, expression)
            if count % 1000 == 0:
                check(count)
            if result is not None:
                yield result


def change_row(row, selected, operation, expression):
    kind, config = operation.type, operation.config
    if kind == "filter":
        return row if expression(row) else None
    if kind == "missing":
        blanks = [name for name in selected if missing(row.get(name))]
        if config["strategy"] == "drop":
            return None if blanks else row
        return {**row, **dict.fromkeys(blanks, config.get("value"))}
    if kind == "rename":
        return {config["target"] if key == selected[0] else key: value for key, value in row.items()}
    if kind == "calculate":
        return {**row, config["target"]: expression(row)}
    if kind == "drop":
        return {key: value for key, value in row.items() if key not in selected}
    if kind == "merge":
        parts = [str(row[name]) for name in selected if not missing(row.get(name))]
        return {**row, config["target"]: config.get("separator", " ").join(parts)}
    if kind == "split":
        targets = config["targets"]
        value = row.get(selected[0])
        parts = [] if missing(value) else str(value).split(config.get("separator", " "), len(targets) - 1)
        return {**row, **dict.fromkeys(targets), **dict(zip(targets, parts))}
    for column in selected:
        value = row.get(column)
        if missing(value):
            continue
        if kind == "trim" and isinstance(value, str):
            row[column] = value.strip()
        elif kind == "standardize" and isinstance(value, str):
            row[column] = {"lower": str.lower, "upper": str.upper, "title": str.title}[config["case"]](value)
        elif kind == "remove_special" and isinstance(value, str):
            row[column] = re.sub(r"[^\w\s]", "", value)
        elif kind == "replace" and value == config.get("from"):
            row[column] = config.get("to")
        elif kind == "convert":
            row[column] = converted(value, config["type"])
        elif kind == "normalize_date":
            try:
                parsed = datetime.strptime(str(value), config["format"]) if config.get("format") else datetime.fromisoformat(str(value))
                row[column] = parsed.date().isoformat()
            except ValueError as exc:
                raise DataError("A value does not match the configured date format") from exc
    return row
