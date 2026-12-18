"""File boundaries shared by the public API and CLI."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from .model import Record, Source, StyleError

PathLike = str | Path
MAX_TEXT = 4 * 1024 * 1024
MAX_OFFICE = 32 * 1024 * 1024
MAX_REFERENCES = 32


def read_source(path: PathLike) -> Source:
    path = Path(path)
    suffix = path.suffix.lower()
    limit = (
        MAX_OFFICE if suffix in {".docx", ".pptx", ".png", ".webp", ".jpg", ".jpeg"} else MAX_TEXT
    )
    if not path.is_file():
        raise StyleError(f"Expected a local file: {path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise StyleError(f"File exceeds {limit // 1024**2} MiB limit: {path}")
    if not data:
        raise StyleError(f"Empty input: {path}")
    return Source(data, suffix)


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def unique_keys(items):
    mapping = dict(items)
    if len(mapping) != len(items):
        raise StyleError("Duplicate JSON keys are ambiguous")
    return mapping


def reject_constant(value):
    raise StyleError("Non-finite JSON number")


def parse_json(text: str):
    try:
        return json.loads(text, object_pairs_hook=unique_keys, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise StyleError("Invalid JSON. Check syntax, unique keys and finite numbers") from exc


def load_record(path: PathLike) -> Record:
    result = parse_json(read_source(path).text)
    if not isinstance(result, dict):
        raise StyleError("Expected a JSON object")
    return result


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def ensure_destination(path: PathLike, inputs: Iterable[PathLike], force: bool = False) -> Path:
    dest = Path(path)
    if dest.is_symlink() or (dest.exists() and not dest.is_file()):
        raise StyleError(f"Output must be a regular file: {dest}")
    for item in inputs:
        other = Path(item)
        if dest.resolve() == other.resolve() or (
            dest.exists() and other.exists() and dest.samefile(other)
        ):
            raise StyleError(f"Output would overwrite an input: {dest}")
    if dest.exists() and not force:
        raise StyleError(f"Output already exists: {dest}. Use a fresh path or --force")
    return dest


def write_file(
    path: PathLike, data: bytes, *, inputs: Iterable[PathLike] = (), force: bool = False
) -> None:
    dest = ensure_destination(path, inputs, force)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if force:
            os.replace(temp, dest)
        else:
            # Exclusive publication also protects against concurrent writers.
            try:
                os.link(temp, dest)
            except FileExistsError as exc:
                raise StyleError(f"Output already exists: {dest}") from exc
            except OSError:
                with dest.open("xb") as output:
                    output.write(data)
    finally:
        temp.unlink(missing_ok=True)
