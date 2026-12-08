#!/usr/bin/env python3
"""Validates the card templates and generates index.json.

Usage:
  python3 scripts/catalog.py validate   check all templates in cards/
  python3 scripts/catalog.py index      check all templates and write index.json
  python3 scripts/catalog.py check      check all templates and fail if index.json is not up to date

The JSON schemas in schema/ cover structure, types, enums and limits. This script adds the rules a schema
cannot express, mirroring the validator of the PAssist app:
- field path syntax (service/customstate/FieldPath.java)
- regular expressions of MATCHES rules and numeric operands of LT, LE, GT, GE
  (service/customstate/CustomStateCardValidator.java)
- file layout: cards/<country>/<company>/<id>.json, unique ids
"""

import hashlib
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "cards"
SCHEMAS = ROOT / "schema"
INDEX = ROOT / "index.json"
INDEX_VERSION = 1

PATH_MEMBERS = ("titlePath", "valuePath", "detailPath", "linkPath")
NUMERIC_OPERATORS = ("LT", "LE", "GT", "GE")
FOLDER_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
INDEX_PATTERN = re.compile(r"-?[0-9]+")
# number syntax of java.math.BigDecimal(String)
NUMBER_PATTERN = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?")
INT_MIN = -(2 ** 31)
INT_MAX = 2 ** 31 - 1


class PathError(ValueError):
    pass


def check_field_path(path):
    """Raises PathError if the path is malformed. Port of FieldPath.parse of the app."""
    text = path.strip()
    pos = 0
    segments = 0
    while pos < len(text):
        c = text[pos]
        if c == "[":
            pos = _parse_bracket(text, pos + 1)
        else:
            if c == ".":
                if segments == 0:
                    raise PathError(f"name expected at position {pos}")
                pos += 1
            elif segments > 0:
                raise PathError(f"'.' or '[' expected at position {pos}")
            pos = _parse_name(text, pos)
        segments += 1


def _parse_name(text, start):
    pos = start
    while pos < len(text) and text[pos] not in ".[":
        c = text[pos]
        if c in "]'\"" or c.isspace():
            raise PathError(f"character not allowed in an unquoted name at position {pos}")
        pos += 1
    if pos == start:
        raise PathError(f"name expected at position {pos}")
    return pos


def _parse_bracket(text, start):
    if start < len(text) and text[start] == "'":
        return _parse_quoted_name(text, start + 1)
    if text.startswith("*]", start):
        return start + 2
    end = text.find("]", start)
    if end < 0:
        raise PathError(f"']' expected at position {len(text)}")
    number = text[start:end]
    if not INDEX_PATTERN.fullmatch(number):
        raise PathError(f"index or quoted name expected at position {start}")
    if not INT_MIN <= int(number) <= INT_MAX:
        raise PathError(f"index out of range at position {start}")
    return end + 1


def _parse_quoted_name(text, start):
    pos = start
    while pos < len(text) and text[pos] != "'":
        if text[pos] == "\\":
            pos += 1
            if pos == len(text) or text[pos] not in "'\\":
                raise PathError(f"only \\' and \\\\ are valid escapes at position {pos}")
        pos += 1
    if pos + 1 >= len(text) or text[pos + 1] != "]":
        raise PathError(f"\"']\" expected at position {min(pos, len(text))}")
    return pos + 2


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def schema_validator(name):
    schema = load_json(SCHEMAS / name)
    validator_class = jsonschema.validators.validator_for(schema)
    validator_class.check_schema(schema)
    try:
        # jsonschema 4.18 and later
        from referencing import Registry, Resource
        resources = [(s["$id"], Resource.from_contents(s)) for s in map(load_json, SCHEMAS.glob("*.schema.json"))]
        return validator_class(schema, registry=Registry().with_resources(resources))
    except ImportError:
        store = {s["$id"]: s for s in map(load_json, SCHEMAS.glob("*.schema.json"))}
        resolver = jsonschema.RefResolver.from_schema(schema, store=store)
        return validator_class(schema, resolver=resolver)


def error_message(error):
    """Returns the message of a schema error, in plain words where the schema message is misleading."""
    path = list(error.absolute_path)
    if error.validator == "maxLength" and path[:2] == ["card", "headers"] and path[-1:] == ["value"]:
        return "header values must be empty, users enter credentials after the import"
    return error.message


def check_template(path, template_validator):
    """Returns the list of errors of one template file."""
    relative = path.relative_to(ROOT).as_posix()
    try:
        template = load_json(path)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return [f"{relative}: not valid JSON: {e}"]
    errors = [
        f"{relative}: {'/'.join(map(str, error.absolute_path)) or '(root)'}: {error_message(error)}"
        for error in sorted(template_validator.iter_errors(template), key=lambda e: list(map(str, e.absolute_path)))
    ]
    if errors:
        return errors

    meta = template["meta"]
    card = template["card"]
    parts = path.relative_to(CARDS).parts
    if len(parts) != 3:
        errors.append(f"{relative}: must be stored as cards/<country>/<company>/<id>.json")
    else:
        country, company, file_name = parts
        if country != meta["country"].lower():
            errors.append(f"{relative}: folder '{country}' does not match meta.country '{meta['country']}'")
        if not FOLDER_PATTERN.fullmatch(company):
            errors.append(f"{relative}: company folder '{company}' must be lower case letters, digits and '-'")
        if file_name != meta["id"] + ".json":
            errors.append(f"{relative}: file name must be meta.id '{meta['id']}' + '.json'")

    for member in PATH_MEMBERS:
        if member in card:
            try:
                check_field_path(card[member])
            except PathError as e:
                errors.append(f"{relative}: card/{member}: {e}")
    for i, rule in enumerate(card.get("rules", [])):
        location = f"{relative}: card/rules/{i}"
        try:
            check_field_path(rule.get("path", ""))
        except PathError as e:
            errors.append(f"{location}/path: {e}")
        operand = rule.get("operand", "")
        if rule["operator"] == "MATCHES":
            if not operand:
                errors.append(f"{location}/operand: a regular expression is required")
            else:
                try:
                    re.compile(operand)
                except re.error as e:
                    errors.append(f"{location}/operand: invalid regular expression: {e}")
        elif rule["operator"] in NUMERIC_OPERATORS:
            if not NUMBER_PATTERN.fullmatch(operand.strip()):
                errors.append(f"{location}/operand: a number is required")
    return errors


def index_entry(path, template):
    entry = dict(template["meta"])
    entry["path"] = path.relative_to(ROOT).as_posix()
    entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return entry


def validate():
    """Returns the errors and the index document built from the valid templates."""
    template_validator = schema_validator("template.schema.json")
    errors = []
    entries = []
    paths = sorted(CARDS.rglob("*")) if CARDS.is_dir() else []
    ids = {}
    for path in paths:
        if path.is_dir():
            continue
        relative = path.relative_to(ROOT).as_posix()
        if path.suffix != ".json":
            errors.append(f"{relative}: only .json template files are allowed in cards/")
            continue
        template_errors = check_template(path, template_validator)
        if template_errors:
            errors.extend(template_errors)
            continue
        template = load_json(path)
        template_id = template["meta"]["id"]
        if template_id in ids:
            errors.append(f"{relative}: meta.id '{template_id}' is already used by {ids[template_id]}")
            continue
        ids[template_id] = relative
        entries.append(index_entry(path, template))
    entries.sort(key=lambda entry: entry["id"])
    index = {"version": INDEX_VERSION, "templates": entries}
    index_errors = [f"index.json: {error.message}" for error in schema_validator("index.schema.json").iter_errors(index)]
    return errors + index_errors, index


def render(index):
    return json.dumps(index, indent=2, ensure_ascii=False) + "\n"


def main(argv):
    command = argv[1] if len(argv) > 1 else "validate"
    if command not in ("validate", "index", "check"):
        print(__doc__, file=sys.stderr)
        return 2
    errors, index = validate()
    for error in errors:
        print(f"ERROR {error}", file=sys.stderr)
    if errors:
        print(f"{len(errors)} error(s)", file=sys.stderr)
        return 1
    print(f"{len(index['templates'])} template(s) valid")
    if command == "index":
        INDEX.write_text(render(index), encoding="utf-8", newline="\n")
        print("index.json written")
    elif command == "check":
        if not INDEX.is_file() or INDEX.read_text(encoding="utf-8") != render(index):
            print("ERROR index.json is not up to date, run: python3 scripts/catalog.py index", file=sys.stderr)
            return 1
        print("index.json is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
