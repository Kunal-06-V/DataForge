import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import regex
from email_validator import EmailNotValidError, validate_email
from pydantic import Field, field_validator

from app.engines.expressions import numeric
from app.engines.tabular import DataError, canonical, missing, percentage, scratch, value_type
from app.schemas import Input

kinds = {
    "required", "email", "numeric", "date", "unique", "min", "max",
    "length", "regex", "allowed", "type",
}
data_types = {"integer", "number", "string", "boolean", "date", "datetime"}


class Rule(Input):
    column: str = Field(min_length=1, max_length=200)
    kind: str
    severity: str = "error"
    config: dict = Field(default_factory=dict)

    @field_validator("kind")
    @classmethod
    def valid_kind(cls, value):
        if value not in kinds:
            raise ValueError("Unsupported validation rule")
        return value

    @field_validator("severity")
    @classmethod
    def valid_severity(cls, value):
        if value not in {"error", "warning", "info"}:
            raise ValueError("Unsupported severity")
        return value


def check_config(rule, columns=None):
    if columns is not None and rule.column not in columns:
        raise DataError(f"Unknown validation column: {rule.column!r}")
    config = rule.config
    if rule.kind in {"min", "max"}:
        numeric(config.get("value"))
    elif rule.kind == "length":
        bounds = [config.get("min", 0), config.get("max", 262144)]
        if any(type(bound) is not int for bound in bounds) or not 0 <= bounds[0] <= bounds[1] <= 262144:
            raise DataError("Length bounds must be ordered nonnegative integers")
    elif rule.kind == "regex":
        pattern = config.get("pattern")
        if not isinstance(pattern, str) or not 1 <= len(pattern) <= 512:
            raise DataError("A regex pattern of at most 512 characters is required")
        try:
            return regex.compile(pattern)
        except regex.error as exc:
            raise DataError("Invalid regex pattern") from exc
    elif rule.kind == "allowed":
        if not isinstance(config.get("values"), list) or not 1 <= len(config["values"]) <= 1000:
            raise DataError("Provide between 1 and 1000 allowed values")
    elif rule.kind == "type" and config.get("type") not in data_types:
        raise DataError("Unsupported target data type")
    return None


def accepted(rule, value, pattern, db, position):
    kind, config = rule.kind, rule.config
    if missing(value):
        return kind != "required"
    if kind == "required":
        return True
    if kind == "email":
        try:
            validate_email(str(value), check_deliverability=False, test_environment=True)
            return True
        except EmailNotValidError:
            return False
    if kind in {"numeric", "min", "max"}:
        try:
            number = numeric(value)
        except DataError:
            return False
        if kind == "numeric":
            return True
        limit = numeric(config["value"])
        return number >= limit if kind == "min" else number <= limit
    if kind == "date":
        try:
            if config.get("format"):
                datetime.strptime(str(value), config["format"])
            else:
                date.fromisoformat(str(value))
            return True
        except (TypeError, ValueError):
            return False
    if kind == "unique":
        return bool(db.execute("INSERT OR IGNORE INTO seen VALUES (?, ?)",
                               (position, canonical(value))).rowcount)
    if kind == "length":
        return config.get("min", 0) <= len(str(value)) <= config.get("max", 262144)
    if kind == "regex":
        try:
            return bool(pattern.fullmatch(str(value), timeout=0.01))
        except TimeoutError as exc:
            raise DataError("A validation regex exceeded its time limit") from exc
    if kind == "allowed":
        return any(type(value) is type(other) and value == other for other in config["values"])
    target = config["type"]
    detected = value_type(value)
    return isinstance(value, str) if target == "string" else (
        detected == target or (target == "number" and detected == "integer")
    )


def evaluate(rows, rules, columns, errors: Path, check):
    patterns = [check_config(rule, columns) for rule in rules]
    counts = Counter()
    total = invalid = warnings = 0
    with scratch() as db, errors.open("w", encoding="utf-8") as output:
        db.execute("CREATE TABLE seen (rule INTEGER, value TEXT, PRIMARY KEY(rule,value)) WITHOUT ROWID")
        for total, row in enumerate(rows, 1):
            failed = False
            for position, (rule, pattern) in enumerate(zip(rules, patterns)):
                value = row.get(rule.column)
                if accepted(rule, value, pattern, db, position):
                    continue
                counts[(rule.column, rule.kind, rule.severity)] += 1
                warnings += rule.severity == "warning"
                failed |= rule.severity == "error"
                entry = {
                    "row": total, "column": rule.column, "value": str(value)[:512] if value is not None else None,
                    "rule": rule.kind, "severity": rule.severity,
                    "message": f"{rule.column} failed the {rule.kind} check",
                }
                output.write(json.dumps(entry, ensure_ascii=False) + "\n")
            invalid += failed
            if total % 1000 == 0:
                check(total)
    return {
        "total_records": total, "valid_records": total - invalid, "invalid_records": invalid,
        "warning_count": warnings, "validity": percentage(total - invalid, total) if rules else None,
        "failure_count": sum(counts.values()),
    }, counts
