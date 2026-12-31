#!/usr/bin/env python3
"""Offline patch/repack tool for DC04U SPV@ firmware images.

This tool uses only the Python 3 standard library. It applies explicit byte
replacements to a copy of a source image, recomputes affected section
checksums, validates the resulting image with ``dc04u_firmware``, and emits a
JSON provenance manifest that can be replayed against the original image.

It refuses to write to an existing file, directory, or symlink and never
modifies the source image.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from typing import Any

import dc04u_firmware as fw

MANIFEST_VERSION = 1
_HEX_DIGITS = re.compile(r"^[0-9a-fA-F]+$")
_HEX_OFFSET = re.compile(r"^0[xX][0-9a-fA-F]+$")
_OPERATION_KEYS = {"offset", "replacement_hex", "op", "comment"}


class PatchError(Exception):
    """Raised for invalid patch specs, unsafe paths, or failed validation."""


def _hex(value: int, width: int = 0) -> str:
    return f"0x{value:0{width}X}" if width else f"0x{value:X}"


def _parse_offset(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise PatchError(f"{label}: offset must be an integer or 0x-prefixed hex string")
    if isinstance(value, int):
        if value < 0:
            raise PatchError(f"{label}: offset {value} is negative")
        return value
    if isinstance(value, str):
        text = value.strip()
        if not _HEX_OFFSET.fullmatch(text):
            raise PatchError(
                f"{label}: offset {value!r} must be an integer or 0x-prefixed hex string"
            )
        return int(text, 16)
    raise PatchError(f"{label}: offset must be an integer or 0x-prefixed hex string")


def _parse_hex_bytes(value: Any, label: str) -> bytes:
    if not isinstance(value, str):
        raise PatchError(f"{label}: replacement_hex must be a hexadecimal string")
    text = value.strip()
    if text.startswith(("0x", "0X")):
        text = text[2:]
    if not text:
        raise PatchError(f"{label}: replacement_hex must not be empty")
    if len(text) % 2 != 0:
        raise PatchError(f"{label}: replacement_hex must have an even number of digits")
    if not _HEX_DIGITS.fullmatch(text):
        raise PatchError(f"{label}: replacement_hex contains non-hexadecimal characters")
    return bytes.fromhex(text)


def validate_patch_spec(
    spec: Any,
    image_size: int | None = None,
) -> list[dict[str, Any]]:
    """Validate and normalize a patch spec.

    The accepted JSON shape is::

        {"operations": [{"offset": 256, "replacement_hex": "00ff"}]}

    ``offset`` may also be a ``0x``-prefixed string. An operation may include
    ``"op": "replace"`` explicitly and an optional string ``comment``. Offset
    bounds and overlap checks are performed here; layout-specific checks and
    checksum recomputation happen when applying the patch.
    """
    if not isinstance(spec, dict):
        raise PatchError("Patch spec must be a JSON object")
    unknown_top_level = set(spec) - {"operations"}
    if unknown_top_level:
        names = ", ".join(sorted(unknown_top_level))
        raise PatchError(f"Unsupported patch spec field(s): {names}")
    if "operations" not in spec:
        raise PatchError("Patch spec is missing required 'operations' list")
    raw_operations = spec["operations"]
    if not isinstance(raw_operations, list):
        raise PatchError("Patch spec 'operations' must be a list")
    if not raw_operations:
        raise PatchError("Patch spec 'operations' must not be empty")

    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(raw_operations):
        label = f"Operation {index}"
        if not isinstance(item, dict):
            raise PatchError(f"{label}: must be a JSON object")
        unknown = set(item) - _OPERATION_KEYS
        if unknown:
            names = ", ".join(sorted(unknown))
            raise PatchError(f"{label}: unsupported operation field(s): {names}")
        if "op" in item and item["op"] != "replace":
            raise PatchError(
                f"{label}: unsupported operation {item['op']!r}; only 'replace' is supported"
            )
        if "offset" not in item:
            raise PatchError(f"{label}: missing required 'offset'")
        if "replacement_hex" not in item:
            raise PatchError(f"{label}: missing required 'replacement_hex'")
        if "comment" in item and not isinstance(item["comment"], str):
            raise PatchError(f"{label}: 'comment' must be a string")

        offset = _parse_offset(item["offset"], label)
        replacement = _parse_hex_bytes(item["replacement_hex"], label)
        length = len(replacement)
        end = offset + length
        if image_size is not None and end > image_size:
            raise PatchError(
                f"{label}: range [{offset}, {end}) is out of bounds for image size {image_size}"
            )
        normalized.append(
            {
                "index": index,
                "offset": offset,
                "end": end,
                "length": length,
                "replacement": replacement,
                "replacement_hex": replacement.hex(),
                "comment": item.get("comment"),
            }
        )

    ordered = sorted(normalized, key=lambda op: (op["offset"], op["end"]))
    for previous, current in zip(ordered, ordered[1:]):
        if current["offset"] < previous["end"]:
            raise PatchError(
                "Overlapping patch operations: "
                f"operation {previous['index']} [{previous['offset']}, {previous['end']}) "
                f"overlaps operation {current['index']} "
                f"[{current['offset']}, {current['end']})"
            )
    return normalized


def load_patch_spec(path: str | os.PathLike[str]) -> Any:
    """Load a JSON patch spec file, raising PatchError on I/O or JSON errors."""
    source = os.fspath(path)
    try:
        with open(source, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        raise PatchError(f"Unable to read patch spec {source!r}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise PatchError(f"Malformed patch spec JSON in {source!r}: {exc}") from exc


def load_manifest(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Load a JSON provenance manifest file."""
    source = os.fspath(path)
    try:
        with open(source, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except OSError as exc:
        raise PatchError(f"Unable to read manifest {source!r}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise PatchError(f"Malformed manifest JSON in {source!r}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PatchError(f"Manifest {source!r} must contain a JSON object")
    return manifest


def _read_bytes(path: str | os.PathLike[str], label: str) -> bytes:
    source = os.fspath(path)
    try:
        with open(source, "rb") as handle:
            return handle.read()
    except OSError as exc:
        raise PatchError(f"Unable to read {label} {source!r}: {exc}") from exc


def _validate_new_output_path(
    path: str | os.PathLike[str],
    source_path: str,
    label: str,
) -> str:
    target = os.fspath(path)
    if os.path.lexists(target):
        if os.path.islink(target):
            kind = "symlink"
        elif os.path.isdir(target):
            kind = "directory"
        else:
            kind = "file"
        raise PatchError(
            f"Refusing to overwrite existing {label} path ({kind}): {target}"
        )
    parent = os.path.dirname(os.path.abspath(target))
    if not os.path.isdir(parent):
        raise PatchError(f"Parent directory for {label} path does not exist: {parent}")
    if os.path.realpath(os.path.abspath(target)) == os.path.realpath(
        os.path.abspath(source_path)
    ):
        raise PatchError(f"Refusing to use source firmware path as {label} path: {target}")
    return target


def _analyze_source(source_bytes: bytes, source_path: str) -> dict[str, Any]:
    try:
        report = fw.parse_firmware(source_bytes, source_path=source_path)
    except fw.FirmwareError as exc:
        raise PatchError(f"Source firmware is not a valid SPV@ image: {exc}") from exc
    if not report["ok"] or not report["valid"]:
        details = "; ".join(report["errors"]) or "image failed parser validation"
        raise PatchError(f"Source firmware failed validation: {details}")
    return report


def _section_contains(section: dict[str, Any], offset: int, length: int = 4) -> bool:
    size = section["size"]
    if size <= 0:
        return False
    start = section["file_offset"]
    return start <= offset and offset + length <= start + size


def _operation_overlaps_section(
    operation: dict[str, Any],
    section: dict[str, Any],
) -> bool:
    size = section["size"]
    if size <= 0:
        return False
    start = section["file_offset"]
    end = start + size
    return operation["offset"] < end and operation["end"] > start


def _validate_protected_ranges(
    operations: list[dict[str, Any]],
    source_report: dict[str, Any],
) -> None:
    section_count = source_report["header"]["section_count"]["value"]
    table_end = fw.HEADER_SIZE + fw.SECTION_RECORD_SIZE * section_count
    for operation in operations:
        if operation["offset"] < table_end:
            raise PatchError(
                f"Operation {operation['index']} range "
                f"[{operation['offset']}, {operation['end']}) intersects protected "
                f"SPV@ header/section table [0, {table_end})"
            )


def compute_section_checksum(
    data: bytes | bytearray,
    section: dict[str, Any],
) -> int:
    """Compute the observed byte-sum checksum for a parsed section record."""
    if section["size"] <= 0:
        return 0
    start = section["file_offset"]
    end = start + section["size"]
    observed = sum(data[start:end])
    field_offset = section["record_offset"] + 12
    if _section_contains(section, field_offset, 4):
        observed -= sum(data[field_offset : field_offset + 4])
    if observed > 0xFFFFFFFF:
        raise PatchError(
            f"Checksum overflow for section {section['name']!r}: {observed}"
        )
    return observed


def _apply_checksum_updates(
    mutable: bytearray,
    source_report: dict[str, Any],
    operations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    sections = source_report["sections"]
    non_empty = [section for section in sections if section["size"] > 0]
    directly_affected = {
        section["index"]
        for section in non_empty
        if any(_operation_overlaps_section(op, section) for op in operations)
    }
    needed = set(directly_affected)

    # Updating a checksum field that lies inside another section's byte range
    # changes that other section's byte sum (the MOD checksum field at offset
    # 60 lies inside CPU), so propagate recomputation to dependencies.
    changed = True
    while changed:
        changed = False
        for section in non_empty:
            if section["index"] in needed:
                continue
            for other_index in list(needed):
                other = next(s for s in sections if s["index"] == other_index)
                field_offset = other["record_offset"] + 12
                if other_index != section["index"] and _section_contains(
                    section, field_offset, 4
                ):
                    needed.add(section["index"])
                    changed = True
                    break

    section_by_index = {section["index"]: section for section in sections}
    dependencies: dict[int, set[int]] = {index: set() for index in needed}
    for first_index in needed:
        field_offset = section_by_index[first_index]["record_offset"] + 12
        for second_index in needed:
            if first_index == second_index:
                continue
            if _section_contains(
                section_by_index[second_index], field_offset, 4
            ):
                dependencies[second_index].add(first_index)

    order: list[int] = []
    remaining = set(needed)
    while remaining:
        ready = sorted(
            index for index in remaining if not (dependencies[index] & remaining)
        )
        if not ready:
            raise PatchError("Circular checksum dependency between firmware sections")
        for index in ready:
            order.append(index)
            remaining.remove(index)

    updates: list[dict[str, Any]] = []
    for index in order:
        section = section_by_index[index]
        start = section["file_offset"]
        end = start + section["size"]
        field_offset = section["record_offset"] + 12
        excluded = _section_contains(section, field_offset, 4)
        observed = sum(mutable[start:end])
        if excluded:
            observed -= sum(mutable[field_offset : field_offset + 4])
        if observed > 0xFFFFFFFF:
            raise PatchError(
                f"Checksum overflow for section {section['name']!r}: {observed}"
            )

        old_field = bytes(mutable[field_offset : field_offset + 4])
        old_value = struct.unpack("<I", old_field)[0]
        new_field = struct.pack("<I", observed)
        mutable[field_offset : field_offset + 4] = new_field
        reason = (
            "patched_section"
            if index in directly_affected
            else "contains_updated_checksum_field"
        )
        updates.append(
            {
                "section_index": section["index"],
                "section_name": section["name"],
                "record_offset": section["record_offset"],
                "record_offset_hex": _hex(section["record_offset"], 5),
                "field_offset": field_offset,
                "field_offset_hex": _hex(field_offset, 5),
                "stored_checksum_excluded_from_sum": excluded,
                "previous_value": old_value,
                "previous_hex": _hex(old_value, 8),
                "new_value": observed,
                "new_hex": _hex(observed, 8),
                "previous_hex_bytes": old_field.hex(),
                "new_hex_bytes": new_field.hex(),
                "changed": old_field != new_field,
                "reason": reason,
            }
        )
    return updates


def _validate_output_image(
    original_bytes: bytes,
    output_bytes: bytes,
    original_report: dict[str, Any],
    operations: list[dict[str, Any]],
    checksum_updates: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[int]]:
    allowed_offsets: set[int] = set()
    for operation in operations:
        allowed_offsets.update(
            range(operation["offset"], operation["offset"] + operation["length"])
        )
    for update in checksum_updates:
        field_offset = update["field_offset"]
        allowed_offsets.update(range(field_offset, field_offset + 4))

    changed_offsets: list[int] = []
    if len(original_bytes) != len(output_bytes):
        raise PatchError("Generated image size changed unexpectedly")
    for offset, (before, after) in enumerate(zip(original_bytes, output_bytes)):
        if before != after:
            if offset not in allowed_offsets:
                raise PatchError(
                    f"Generated image changed unexpected byte at offset {_hex(offset)}"
                )
            changed_offsets.append(offset)

    try:
        output_report = fw.parse_firmware(output_bytes)
    except fw.FirmwareError as exc:
        raise PatchError(f"Generated output failed firmware parsing: {exc}") from exc
    if (
        not output_report["ok"]
        or not output_report["valid"]
        or output_report["errors"]
    ):
        details = "; ".join(output_report["errors"]) or "parser reported invalid image"
        raise PatchError(f"Generated output failed validation: {details}")

    for name, original_field in original_report["header"].items():
        output_field = output_report["header"].get(name)
        if output_field is None or output_field["value"] != original_field["value"]:
            raise PatchError(
                f"Generated output changed protected header field {name!r} "
                f"(offset {original_field['offset']})"
            )

    original_sections = original_report["sections"]
    output_sections = output_report["sections"]
    if len(original_sections) != len(output_sections):
        raise PatchError(
            "Generated output changed section count: "
            f"{len(original_sections)} -> {len(output_sections)}"
        )
    for original_section, output_section in zip(
        original_sections, output_sections
    ):
        for key in (
            "index",
            "record_offset",
            "name",
            "load_address",
            "file_offset",
            "size",
        ):
            if output_section[key] != original_section[key]:
                raise PatchError(
                    f"Generated output changed section layout field {key!r} "
                    f"for section {original_section['name']!r}"
                )
        if not output_section["range_valid"]:
            raise PatchError(
                f"Generated output section {output_section['name']!r} is out of bounds"
            )
        if not output_section["checksum"]["match"]:
            raise PatchError(
                f"Generated output checksum mismatch for section "
                f"{output_section['name']!r}"
            )

    for label in ("date", "time"):
        original_meta = original_report["build_metadata"][label]
        output_meta = output_report["build_metadata"][label]
        for key in ("pointer", "file_offset", "status", "value"):
            if output_meta[key] != original_meta[key]:
                raise PatchError(
                    f"Generated output changed build {label} metadata field {key!r}"
                )

    for update in checksum_updates:
        section = output_report["sections"][update["section_index"]]
        if section["stored_checksum"] != update["new_value"]:
            raise PatchError(
                f"Checksum update mismatch for section {update['section_name']!r}"
            )

    return output_report, changed_offsets


def _build_changed_ranges(
    source_bytes: bytes,
    output_bytes: bytes,
    changed_offsets: list[int],
) -> list[dict[str, Any]]:
    if not changed_offsets:
        return []
    ranges: list[dict[str, Any]] = []
    start = previous = changed_offsets[0]
    for offset in changed_offsets[1:]:
        if offset == previous + 1:
            previous = offset
            continue
        ranges.append(_make_changed_range(source_bytes, output_bytes, start, previous))
        start = previous = offset
    ranges.append(_make_changed_range(source_bytes, output_bytes, start, previous))
    return ranges


def _make_changed_range(
    source_bytes: bytes,
    output_bytes: bytes,
    first_offset: int,
    last_offset: int,
) -> dict[str, Any]:
    end = last_offset + 1
    return {
        "offset": first_offset,
        "offset_hex": _hex(first_offset),
        "length": end - first_offset,
        "original_hex": source_bytes[first_offset:end].hex(),
        "replacement_hex": output_bytes[first_offset:end].hex(),
    }


def _build_manifest(
    source_path: str,
    output_path: str,
    source_bytes: bytes,
    output_bytes: bytes,
    checksum_updates: list[dict[str, Any]],
    operations: list[dict[str, Any]],
    changed_offsets: list[int],
) -> dict[str, Any]:
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    output_sha256 = hashlib.sha256(output_bytes).hexdigest()
    operation_entries: list[dict[str, Any]] = []
    for operation in operations:
        start = operation["offset"]
        end = operation["end"]
        old_bytes = source_bytes[start:end]
        entry: dict[str, Any] = {
            "index": operation["index"],
            "offset": start,
            "offset_hex": _hex(start),
            "length": operation["length"],
            "original_hex": old_bytes.hex(),
            "replacement_hex": operation["replacement_hex"],
            "changed": old_bytes != operation["replacement"],
        }
        if operation.get("comment") is not None:
            entry["comment"] = operation["comment"]
        operation_entries.append(entry)

    changed_ranges = _build_changed_ranges(
        source_bytes, output_bytes, changed_offsets
    )
    return {
        "manifest_version": MANIFEST_VERSION,
        "tool": "dc04u_firmware_patch.py",
        "source": {
            "path": source_path,
            "size": len(source_bytes),
            "sha256": source_sha256,
        },
        "output": {
            "path": output_path,
            "size": len(output_bytes),
            "sha256": output_sha256,
        },
        "operations": operation_entries,
        "patched_file_offsets": changed_offsets,
        "checksum_updates": checksum_updates,
        "changed_ranges": changed_ranges,
        "replay": {
            "description": (
                "Apply each changed_ranges replacement_hex at offset to the "
                "original source image bytes."
            ),
            "source_sha256": source_sha256,
            "expected_output_sha256": output_sha256,
            "change_count": len(changed_ranges),
        },
        "validation": {
            "parser_valid": True,
            "header_preserved": True,
            "section_layout_preserved": True,
            "build_metadata_preserved": True,
            "untouched_bytes_preserved": True,
        },
    }


def _write_new_file(path: str, data: bytes) -> None:
    try:
        handle = open(path, "xb")
    except FileExistsError as exc:
        raise PatchError(f"Refusing to overwrite existing output path: {path}") from exc
    except OSError as exc:
        raise PatchError(f"Unable to create output file {path!r}: {exc}") from exc
    try:
        with handle:
            handle.write(data)
    except OSError as exc:
        try:
            os.remove(path)
        except OSError:
            pass
        raise PatchError(f"Unable to write output file {path!r}: {exc}") from exc


def apply_patch(
    source_path: str | os.PathLike[str],
    output_path: str | os.PathLike[str],
    patch_spec: Any,
    manifest_path: str | os.PathLike[str] | None = None,
    *,
    expected_source_sha256: str | None = None,
) -> dict[str, Any]:
    """Apply a patch spec to a copy of the source firmware image.

    ``patch_spec`` may be a parsed spec mapping or a path to a JSON spec file.
    Returns the provenance manifest. Refuses existing/symlink output paths and
    never modifies the source file. When ``expected_source_sha256`` is set,
    the source bytes are re-hashed after reading and a mismatch raises
    ``PatchError`` before any output is generated.
    """
    source = os.fspath(source_path)
    output = _validate_new_output_path(output_path, source, "output")
    manifest_target: str | None = None
    if manifest_path is not None:
        manifest_target = _validate_new_output_path(
            manifest_path, source, "manifest"
        )
        if os.path.realpath(os.path.abspath(manifest_target)) == os.path.realpath(
            os.path.abspath(output)
        ):
            raise PatchError("Manifest path must differ from output firmware path")

    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or not re.fullmatch(
            r"[0-9a-fA-F]{64}", expected_source_sha256
        ):
            raise PatchError(
                "expected_source_sha256 must be a 64-character hexadecimal SHA-256 digest"
            )
    spec = load_patch_spec(patch_spec) if isinstance(
        patch_spec, (str, os.PathLike)
    ) else patch_spec
    source_bytes = _read_bytes(source, "source firmware")
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    if expected_source_sha256 is not None and source_sha256 != expected_source_sha256.lower():
        raise PatchError(
            f"Source firmware SHA-256 {source_sha256} does not match expected "
            f"{expected_source_sha256.lower()}"
        )
    source_report = _analyze_source(source_bytes, source)

    operations = validate_patch_spec(spec, image_size=len(source_bytes))
    _validate_protected_ranges(operations, source_report)

    mutable = bytearray(source_bytes)
    for operation in operations:
        start = operation["offset"]
        mutable[start : operation["end"]] = operation["replacement"]

    checksum_updates = _apply_checksum_updates(
        mutable, source_report, operations
    )
    output_bytes = bytes(mutable)
    _output_report, changed_offsets = _validate_output_image(
        source_bytes,
        output_bytes,
        source_report,
        operations,
        checksum_updates,
    )
    manifest = _build_manifest(
        source,
        output,
        source_bytes,
        output_bytes,
        checksum_updates,
        operations,
        changed_offsets,
    )

    # Confirm the emitted provenance can actually reproduce the image before
    # writing either artifact.
    replayed = _replay_manifest_bytes(source_bytes, manifest)
    if replayed != output_bytes:
        raise PatchError("Internal error: manifest replay does not reproduce output")

    created_output = False
    created_manifest = False
    try:
        _write_new_file(output, output_bytes)
        created_output = True
        written_output = _read_bytes(output, "output firmware")
        if written_output != output_bytes:
            raise PatchError("Output firmware readback did not match generated bytes")
        if manifest_target is not None:
            manifest_text = json.dumps(manifest, indent=2) + "\n"
            _write_new_file(manifest_target, manifest_text.encode("utf-8"))
            created_manifest = True
        source_after = _read_bytes(source, "source firmware")
        if hashlib.sha256(source_after).hexdigest() != source_sha256:
            raise PatchError("Source firmware changed during patch generation")
    except Exception:
        for path, created in (
            (manifest_target, created_manifest),
            (output, created_output),
        ):
            if created and path is not None:
                try:
                    os.remove(path)
                except OSError:
                    pass
        raise
    return manifest


def _require_int(value: Any, label: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PatchError(f"{label} must be an integer")
    if minimum is not None and value < minimum:
        raise PatchError(f"{label} must be >= {minimum}")
    return value


def _parse_manifest_hex(value: Any, label: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise PatchError(f"{label} must be a non-empty hexadecimal string")
    if len(value) % 2 != 0 or not _HEX_DIGITS.fullmatch(value):
        raise PatchError(f"{label} must be an even-length hexadecimal string")
    return bytes.fromhex(value)


def _replay_manifest_bytes(
    source_bytes: bytes,
    manifest: dict[str, Any],
) -> bytes:
    if not isinstance(manifest, dict):
        raise PatchError("Manifest must be a JSON object")
    if manifest.get("manifest_version") != MANIFEST_VERSION:
        raise PatchError(
            f"Unsupported manifest_version {manifest.get('manifest_version')!r}; "
            f"expected {MANIFEST_VERSION}"
        )
    source_info = manifest.get("source")
    output_info = manifest.get("output")
    if not isinstance(source_info, dict) or not isinstance(output_info, dict):
        raise PatchError("Manifest must contain 'source' and 'output' objects")
    source_size = _require_int(source_info.get("size"), "manifest source.size", minimum=0)
    output_size = _require_int(output_info.get("size"), "manifest output.size", minimum=0)
    source_sha = source_info.get("sha256")
    output_sha = output_info.get("sha256")
    if not isinstance(source_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", source_sha):
        raise PatchError("Manifest source.sha256 must be a lowercase SHA-256 hex digest")
    if not isinstance(output_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", output_sha):
        raise PatchError("Manifest output.sha256 must be a lowercase SHA-256 hex digest")
    if len(source_bytes) != source_size:
        raise PatchError(
            f"Source image size {len(source_bytes)} does not match manifest size {source_size}"
        )
    actual_source_sha = hashlib.sha256(source_bytes).hexdigest()
    if actual_source_sha != source_sha:
        raise PatchError(
            f"Source image SHA-256 {actual_source_sha} does not match manifest {source_sha}"
        )

    ranges = manifest.get("changed_ranges")
    if not isinstance(ranges, list):
        raise PatchError("Manifest must contain a 'changed_ranges' list")
    parsed_ranges: list[tuple[int, int, bytes]] = []
    for index, entry in enumerate(ranges):
        label = f"Manifest changed_ranges[{index}]"
        if not isinstance(entry, dict):
            raise PatchError(f"{label} must be an object")
        offset = _require_int(entry.get("offset"), f"{label}.offset", minimum=0)
        length = _require_int(entry.get("length"), f"{label}.length", minimum=1)
        original = _parse_manifest_hex(entry.get("original_hex"), f"{label}.original_hex")
        replacement = _parse_manifest_hex(
            entry.get("replacement_hex"), f"{label}.replacement_hex"
        )
        if len(original) != length or len(replacement) != length:
            raise PatchError(f"{label} hex byte lengths do not match length {length}")
        end = offset + length
        if end > len(source_bytes):
            raise PatchError(
                f"{label} range [{offset}, {end}) exceeds source size {len(source_bytes)}"
            )
        if source_bytes[offset:end] != original:
            raise PatchError(
                f"{label} original_hex does not match the provided source image"
            )
        parsed_ranges.append((offset, end, replacement))

    ordered = sorted(parsed_ranges, key=lambda item: item[0])
    for previous, current in zip(ordered, ordered[1:]):
        if current[0] < previous[1]:
            raise PatchError("Manifest changed_ranges contains overlapping ranges")

    mutable = bytearray(source_bytes)
    for offset, end, replacement in parsed_ranges:
        mutable[offset:end] = replacement
    result = bytes(mutable)

    actual_changed = [
        index
        for index, (before, after) in enumerate(zip(source_bytes, result))
        if before != after
    ]

    operations = manifest.get("operations")
    if not isinstance(operations, list) or not operations:
        raise PatchError("Manifest must contain a non-empty 'operations' list")
    operation_ranges: list[tuple[int, int]] = []
    for index, operation in enumerate(operations):
        label = f"Manifest operations[{index}]"
        if not isinstance(operation, dict):
            raise PatchError(f"{label} must be an object")
        for key in (
            "index",
            "offset",
            "offset_hex",
            "length",
            "original_hex",
            "replacement_hex",
            "changed",
        ):
            if key not in operation:
                raise PatchError(f"{label} is missing required field {key!r}")
        listed_index = _require_int(
            operation["index"], f"{label}.index", minimum=0
        )
        if listed_index != index:
            raise PatchError(f"{label}.index must equal its position {index}")
        offset = _require_int(operation["offset"], f"{label}.offset", minimum=0)
        length = _require_int(operation["length"], f"{label}.length", minimum=1)
        if operation["offset_hex"] != _hex(offset):
            raise PatchError(f"{label}.offset_hex does not match offset")
        original = _parse_manifest_hex(
            operation["original_hex"], f"{label}.original_hex"
        )
        replacement = _parse_manifest_hex(
            operation["replacement_hex"], f"{label}.replacement_hex"
        )
        if len(original) != length or len(replacement) != length:
            raise PatchError(f"{label} hex byte lengths do not match length {length}")
        end = offset + length
        if end > len(source_bytes):
            raise PatchError(
                f"{label} range [{offset}, {end}) exceeds source size {len(source_bytes)}"
            )
        if source_bytes[offset:end] != original:
            raise PatchError(
                f"{label}.original_hex does not match the provided source image"
            )
        if result[offset:end] != replacement:
            raise PatchError(
                f"{label}.replacement_hex does not match the replayed image"
            )
        changed = operation["changed"]
        if not isinstance(changed, bool):
            raise PatchError(f"{label}.changed must be a boolean")
        if changed != (original != replacement):
            raise PatchError(f"{label}.changed does not match original/replacement bytes")
        if "comment" in operation and not isinstance(operation["comment"], str):
            raise PatchError(f"{label}.comment must be a string")
        operation_ranges.append((offset, end))
    ordered_operations = sorted(operation_ranges)
    for previous, current in zip(ordered_operations, ordered_operations[1:]):
        if current[0] < previous[1]:
            raise PatchError("Manifest operations contain overlapping ranges")

    if "patched_file_offsets" not in manifest:
        raise PatchError("Manifest must contain 'patched_file_offsets'")
    listed_offsets = manifest["patched_file_offsets"]
    if not isinstance(listed_offsets, list) or any(
        isinstance(item, bool) or not isinstance(item, int)
        for item in listed_offsets
    ):
        raise PatchError("Manifest patched_file_offsets must be a list of integers")
    if listed_offsets != actual_changed:
        raise PatchError(
            "Manifest patched_file_offsets does not exactly match replayed changed offsets"
        )

    if "checksum_updates" not in manifest:
        raise PatchError("Manifest must contain 'checksum_updates'")
    updates = manifest["checksum_updates"]
    if not isinstance(updates, list):
        raise PatchError("Manifest checksum_updates must be a list")
    try:
        source_report = fw.parse_firmware(source_bytes)
    except fw.FirmwareError:
        source_report = None
    checksum_ranges: list[tuple[int, int]] = []
    seen_checksum_fields: set[int] = set()
    for index, update in enumerate(updates):
        label = f"Manifest checksum_updates[{index}]"
        if not isinstance(update, dict):
            raise PatchError(f"{label} must be an object")
        for key in (
            "section_index",
            "section_name",
            "record_offset",
            "record_offset_hex",
            "field_offset",
            "field_offset_hex",
            "stored_checksum_excluded_from_sum",
            "previous_value",
            "previous_hex",
            "new_value",
            "new_hex",
            "previous_hex_bytes",
            "new_hex_bytes",
            "changed",
            "reason",
        ):
            if key not in update:
                raise PatchError(f"{label} is missing required field {key!r}")
        section_index = _require_int(
            update["section_index"], f"{label}.section_index", minimum=0
        )
        if not isinstance(update["section_name"], str) or not update["section_name"]:
            raise PatchError(f"{label}.section_name must be a non-empty string")
        record_offset = _require_int(
            update["record_offset"], f"{label}.record_offset", minimum=0
        )
        if update["record_offset_hex"] != _hex(record_offset, 5):
            raise PatchError(f"{label}.record_offset_hex does not match record_offset")
        field_offset = _require_int(
            update["field_offset"], f"{label}.field_offset", minimum=0
        )
        if field_offset != record_offset + 12:
            raise PatchError(f"{label}.field_offset must equal record_offset + 12")
        if update["field_offset_hex"] != _hex(field_offset, 5):
            raise PatchError(f"{label}.field_offset_hex does not match field_offset")
        if field_offset in seen_checksum_fields:
            raise PatchError(f"{label} duplicates checksum field offset {field_offset}")
        seen_checksum_fields.add(field_offset)
        if field_offset + 4 > len(source_bytes):
            raise PatchError(f"{label}.field_offset is out of bounds")
        excluded = update["stored_checksum_excluded_from_sum"]
        if not isinstance(excluded, bool):
            raise PatchError(
                f"{label}.stored_checksum_excluded_from_sum must be a boolean"
            )
        previous = _parse_manifest_hex(
            update["previous_hex_bytes"], f"{label}.previous_hex_bytes"
        )
        new = _parse_manifest_hex(
            update["new_hex_bytes"], f"{label}.new_hex_bytes"
        )
        if len(previous) != 4 or len(new) != 4:
            raise PatchError(f"{label} checksum field bytes must be 4 bytes long")
        if source_bytes[field_offset : field_offset + 4] != previous:
            raise PatchError(
                f"{label} previous_hex_bytes does not match the source image"
            )
        if result[field_offset : field_offset + 4] != new:
            raise PatchError(
                f"{label} new_hex_bytes does not match the replayed image"
            )
        previous_value = _require_int(
            update["previous_value"], f"{label}.previous_value", minimum=0
        )
        new_value = _require_int(
            update["new_value"], f"{label}.new_value", minimum=0
        )
        if previous_value != struct.unpack("<I", previous)[0]:
            raise PatchError(f"{label}.previous_value does not match previous bytes")
        if new_value != struct.unpack("<I", new)[0]:
            raise PatchError(f"{label}.new_value does not match new bytes")
        if update["previous_hex"] != _hex(previous_value, 8):
            raise PatchError(f"{label}.previous_hex does not match previous_value")
        if update["new_hex"] != _hex(new_value, 8):
            raise PatchError(f"{label}.new_hex does not match new_value")
        changed = update["changed"]
        if not isinstance(changed, bool):
            raise PatchError(f"{label}.changed must be a boolean")
        if changed != (previous != new):
            raise PatchError(f"{label}.changed does not match checksum bytes")
        reason = update["reason"]
        if reason not in {"patched_section", "contains_updated_checksum_field"}:
            raise PatchError(f"{label}.reason is not supported: {reason!r}")
        if source_report is not None:
            sections = source_report["sections"]
            if section_index >= len(sections):
                raise PatchError(f"{label}.section_index is out of range")
            section = sections[section_index]
            if section["index"] != section_index:
                raise PatchError(f"{label}.section_index does not match section order")
            if section["name"] != update["section_name"]:
                raise PatchError(f"{label}.section_name does not match source section")
            if section["record_offset"] != record_offset:
                raise PatchError(
                    f"{label}.record_offset does not match source section record"
                )
            if excluded != _section_contains(section, field_offset, 4):
                raise PatchError(
                    f"{label}.stored_checksum_excluded_from_sum does not match section"
                )
            expected_checksum = compute_section_checksum(result, section)
            if new_value != expected_checksum:
                raise PatchError(
                    f"{label}.new_value does not match replayed section checksum"
                )
            directly_affected = any(
                start < section["file_offset"] + section["size"]
                and end > section["file_offset"]
                for start, end in operation_ranges
            ) if section["size"] > 0 else False
            expected_reason = (
                "patched_section"
                if directly_affected
                else "contains_updated_checksum_field"
            )
            if reason != expected_reason:
                raise PatchError(f"{label}.reason does not match affected sections")
        checksum_ranges.append((field_offset, field_offset + 4))

    covered_offsets: set[int] = set()
    for start, end in operation_ranges:
        covered_offsets.update(range(start, end))
    for start, end in checksum_ranges:
        covered_offsets.update(range(start, end))
    for offset in actual_changed:
        if offset not in covered_offsets:
            raise PatchError(
                f"Manifest changed byte at offset {_hex(offset)} is not covered "
                "by operations or checksum_updates"
            )

    validation = manifest.get("validation")
    if not isinstance(validation, dict):
        raise PatchError("Manifest must contain a 'validation' object")
    for key in (
        "parser_valid",
        "header_preserved",
        "section_layout_preserved",
        "build_metadata_preserved",
        "untouched_bytes_preserved",
    ):
        if key not in validation:
            raise PatchError(f"Manifest validation is missing required field {key!r}")
        if validation[key] is not True:
            raise PatchError(f"Manifest validation.{key} must be true")

    if len(result) != output_size:
        raise PatchError(
            f"Replayed image size {len(result)} does not match manifest size {output_size}"
        )
    reproduced_sha = hashlib.sha256(result).hexdigest()
    if reproduced_sha != output_sha:
        raise PatchError(
            f"Replayed image SHA-256 {reproduced_sha} does not match manifest {output_sha}"
        )
    return result


def replay_manifest(
    source_path: str | os.PathLike[str],
    manifest: dict[str, Any] | str | os.PathLike[str],
) -> bytes:
    """Replay a manifest's recorded changes onto the source image bytes."""
    source = os.fspath(source_path)
    manifest_obj = load_manifest(manifest) if isinstance(
        manifest, (str, os.PathLike)
    ) else manifest
    source_bytes = _read_bytes(source, "source firmware")
    return _replay_manifest_bytes(source_bytes, manifest_obj)


def verify_manifest(
    source_path: str | os.PathLike[str],
    manifest: dict[str, Any] | str | os.PathLike[str],
    output_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Replay a manifest and verify it reproduces a valid image digest."""
    source = os.fspath(source_path)
    manifest_obj = load_manifest(manifest) if isinstance(
        manifest, (str, os.PathLike)
    ) else manifest
    source_bytes = _read_bytes(source, "source firmware")
    replayed = _replay_manifest_bytes(source_bytes, manifest_obj)
    try:
        report = fw.parse_firmware(replayed)
    except fw.FirmwareError as exc:
        raise PatchError(f"Replayed image failed firmware parsing: {exc}") from exc
    if not report["ok"] or not report["valid"] or report["errors"]:
        details = "; ".join(report["errors"]) or "parser reported invalid image"
        raise PatchError(f"Replayed image failed validation: {details}")

    output_file_matches: bool | None = None
    output_target = None if output_path is None else os.fspath(output_path)
    if output_target is not None:
        actual = _read_bytes(output_target, "output firmware")
        if actual != replayed:
            actual_sha = hashlib.sha256(actual).hexdigest()
            expected_sha = hashlib.sha256(replayed).hexdigest()
            raise PatchError(
                f"Output file {output_target!r} does not match manifest replay "
                f"(file SHA-256 {actual_sha}, expected {expected_sha})"
            )
        output_file_matches = True

    return {
        "ok": True,
        "source_sha256": manifest_obj["source"]["sha256"],
        "output_sha256": manifest_obj["output"]["sha256"],
        "reproduced_sha256": hashlib.sha256(replayed).hexdigest(),
        "matches_manifest": True,
        "parser_valid": True,
        "replayed_size": len(replayed),
        "output_path": output_target,
        "output_file_matches": output_file_matches,
    }


def _human_summary(manifest: dict[str, Any]) -> str:
    lines = [
        f"Source: {manifest['source']['path']}",
        f"  size {manifest['source']['size']} bytes, sha256 {manifest['source']['sha256']}",
        f"Output: {manifest['output']['path']}",
        f"  size {manifest['output']['size']} bytes, sha256 {manifest['output']['sha256']}",
        f"Operations: {len(manifest['operations'])}",
    ]
    for operation in manifest["operations"]:
        lines.append(
            f"  offset {operation['offset']} ({operation['offset_hex']}), "
            f"length {operation['length']}, replacement {operation['replacement_hex']}"
        )
    lines.append(f"Changed ranges: {len(manifest['changed_ranges'])}")
    for changed in manifest["changed_ranges"]:
        lines.append(
            f"  offset {changed['offset']} ({changed['offset_hex']}), "
            f"length {changed['length']}, "
            f"{changed['original_hex']} -> {changed['replacement_hex']}"
        )
    lines.append(f"Checksum updates: {len(manifest['checksum_updates'])}")
    for update in manifest["checksum_updates"]:
        lines.append(
            f"  {update['section_name']} field {update['field_offset_hex']}: "
            f"{update['previous_hex']} -> {update['new_hex']} "
            f"({'changed' if update['changed'] else 'unchanged'})"
        )
    lines.append(f"Validated: {manifest['validation']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Offline DC04U SPV@ firmware patch/repacker with checksum updates "
            "and replayable JSON provenance manifests"
        )
    )
    parser.add_argument("firmware", help="Path to the original firmware image")
    parser.add_argument("--spec", help="JSON patch spec file (patch mode)")
    parser.add_argument(
        "--output",
        help=(
            "New output firmware path (patch mode) or existing output file to "
            "compare (verify mode)"
        ),
    )
    parser.add_argument(
        "--manifest",
        help="New manifest JSON path to write (patch mode)",
    )
    parser.add_argument(
        "--verify-manifest",
        help="Replay and verify an existing manifest JSON against the firmware",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    if args.verify_manifest:
        if args.spec or args.manifest:
            parser.error("--verify-manifest cannot be combined with --spec or --manifest")
        try:
            report = verify_manifest(
                args.firmware,
                args.verify_manifest,
                output_path=args.output,
            )
        except PatchError as exc:
            if args.json:
                print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                print(f"Error: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                "Manifest replay verified: "
                f"source {report['source_sha256']} -> output {report['output_sha256']}"
            )
            if report["output_path"] is not None:
                print(
                    f"Output file {report['output_path']} matches replay: "
                    f"{report['output_file_matches']}"
                )
        return 0

    if not args.spec:
        parser.error("--spec is required in patch mode")
    if not args.output:
        parser.error("--output is required in patch mode")
    try:
        manifest = apply_patch(
            args.firmware,
            args.output,
            args.spec,
            manifest_path=args.manifest,
        )
    except PatchError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(manifest, indent=2))
    else:
        print(_human_summary(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
