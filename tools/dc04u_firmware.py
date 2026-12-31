#!/usr/bin/env python3
"""Read-only parser, validator, and safe extractor for DC04U SPV@ firmware images.

This tool uses only the Python 3 standard library. It never modifies the input
image and refuses to extract into an existing path.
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

EXPECTED_MAGIC = 0x40565053  # 'SPV@' at offset 4
EXPECTED_USER_FLAG = 0x4F414D41  # 'AMAO' at offset 12
HEADER_SIZE = 32
SECTION_RECORD_SIZE = 16
MAX_METADATA_STRING = 256
SAFE_SECTION_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


class FirmwareError(Exception):
    """Base error for malformed or unsupported firmware images."""


class ExtractionError(FirmwareError):
    """Raised when a safe extraction request cannot be satisfied."""


def _hex(value: int, width: int = 0) -> str:
    return f"0x{value:0{width}X}" if width else f"0x{value:X}"


def _field(offset: int, value: int, *, width: int = 0, **extra: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {"offset": offset, "value": value, "hex": _hex(value, width)}
    entry.update(extra)
    return entry


def _display_text(text: str) -> str:
    """Escape control/non-ASCII characters before printing untrusted text."""
    return text.encode("unicode_escape").decode("ascii")


def _parse_header(data: bytes) -> dict[str, Any]:
    if len(data) < HEADER_SIZE:
        raise FirmwareError(
            f"Firmware image is too short for a {HEADER_SIZE}-byte header "
            f"(got {len(data)} bytes)"
        )

    (
        unknown0,
        magic,
        code_address,
        user_flag,
        code_size,
        date_pointer,
        time_pointer,
        section_count,
    ) = struct.unpack_from("<8I", data, 0)

    if magic != EXPECTED_MAGIC:
        raise FirmwareError(
            f"Unrecognized firmware magic at offset 4: expected "
            f"{_hex(EXPECTED_MAGIC, 8)} ('SPV@'), got {_hex(magic, 8)}"
        )
    if user_flag != EXPECTED_USER_FLAG:
        raise FirmwareError(
            f"Unsupported user flag at offset 12: expected "
            f"{_hex(EXPECTED_USER_FLAG, 8)} ('AMAO'), got {_hex(user_flag, 8)}"
        )

    table_end = HEADER_SIZE + SECTION_RECORD_SIZE * section_count
    if table_end > len(data):
        raise FirmwareError(
            f"Section table for {section_count} records ends at {table_end}, "
            f"beyond image length {len(data)}"
        )

    return {
        "unknown_offset0": _field(
            0,
            unknown0,
            width=8,
            known=False,
            note="First header field is not documented; preserved without interpretation.",
        ),
        "magic": _field(4, magic, width=8, ascii="SPV@"),
        "code_region_address": _field(8, code_address, width=8),
        "user_flag": _field(12, user_flag, width=8, ascii="AMAO"),
        "code_region_size": _field(16, code_size),
        "build_date_pointer": _field(20, date_pointer, width=8),
        "build_time_pointer": _field(24, time_pointer, width=8),
        "section_count": _field(28, section_count),
    }


def _parse_sections(
    data: bytes,
    section_count: int,
    errors: list[str],
) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    image_size = len(data)

    for index in range(section_count):
        record_offset = HEADER_SIZE + index * SECTION_RECORD_SIZE
        raw_name, load_address, size, stored_checksum = struct.unpack_from(
            "<4sIII", data, record_offset
        )
        name = raw_name.split(b"\x00", 1)[0].decode("ascii", errors="replace")
        file_offset = load_address & 0xFFFFFF

        if size == 0:
            in_bounds = True
            chunk = b""
            range_error = None
        elif file_offset <= image_size and size <= image_size - file_offset:
            in_bounds = True
            chunk = data[file_offset : file_offset + size]
            range_error = None
        else:
            in_bounds = False
            chunk = None
            range_error = (
                f"Section {name or index!r} range {_hex(file_offset, 5)}+"
                f"{_hex(size)} ({file_offset}+{size}) exceeds image size "
                f"{image_size} ({_hex(image_size)})"
            )
            errors.append(range_error)

        checksum_field_offset = record_offset + 12
        excluded_range = None
        if in_bounds:
            observed = sum(chunk)
            if (
                size > 0
                and file_offset <= checksum_field_offset
                and checksum_field_offset + 4 <= file_offset + size
            ):
                excluded_sum = sum(data[checksum_field_offset : checksum_field_offset + 4])
                observed -= excluded_sum
                excluded_range = {
                    "offset": checksum_field_offset,
                    "offset_hex": _hex(checksum_field_offset, 5),
                    "length": 4,
                    "reason": "section record checksum field excluded from byte sum",
                }
            checksum_match = observed == stored_checksum
            if not checksum_match:
                errors.append(
                    f"Checksum mismatch for section {name or index!r}: "
                    f"expected {_hex(stored_checksum, 8)}, "
                    f"observed {_hex(observed, 8)}"
                )
            section_sha256 = hashlib.sha256(chunk).hexdigest()
        else:
            observed = None
            checksum_match = False
            section_sha256 = None

        sections.append(
            {
                "index": index,
                "record_offset": record_offset,
                "record_offset_hex": _hex(record_offset, 5),
                "name": name,
                "load_address": load_address,
                "load_address_hex": _hex(load_address, 8),
                "file_offset": file_offset,
                "file_offset_hex": _hex(file_offset, 5),
                "size": size,
                "size_hex": _hex(size),
                "stored_checksum": stored_checksum,
                "stored_checksum_hex": _hex(stored_checksum, 8),
                "range_valid": in_bounds,
                "range_error": range_error,
                "zero_length_offset_beyond_eof": size == 0 and file_offset > image_size,
                "sha256": section_sha256,
                "checksum": {
                    "expected": stored_checksum,
                    "expected_hex": _hex(stored_checksum, 8),
                    "observed": observed,
                    "observed_hex": None if observed is None else _hex(observed, 8),
                    "match": checksum_match,
                    "evaluated": in_bounds,
                    "excluded_image_range": excluded_range,
                },
            }
        )

    return sections


def _resolve_metadata(
    data: bytes,
    pointer: int,
    label: str,
    warnings: list[str],
) -> dict[str, Any]:
    file_offset = pointer & 0xFFFFFF
    result: dict[str, Any] = {
        "pointer": pointer,
        "pointer_hex": _hex(pointer, 8),
        "file_offset": file_offset,
        "file_offset_hex": _hex(file_offset, 5),
        "status": "unknown",
        "value": None,
        "error": None,
    }

    if file_offset >= len(data):
        message = (
            f"Build {label} pointer {_hex(pointer, 8)} resolves to file offset "
            f"{_hex(file_offset, 5)}, outside image bounds ({len(data)} bytes)"
        )
        result["error"] = message
        warnings.append(message)
        return result

    search_end = min(len(data), file_offset + MAX_METADATA_STRING)
    terminator = data.find(b"\x00", file_offset, search_end)
    if terminator == -1:
        message = (
            f"Build {label} string at file offset {_hex(file_offset, 5)} has no "
            f"NUL terminator within bounds"
        )
        result["error"] = message
        warnings.append(message)
        return result

    raw = data[file_offset:terminator]
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        message = (
            f"Build {label} string at file offset {_hex(file_offset, 5)} is not ASCII"
        )
        result["error"] = message
        warnings.append(message)
        return result

    if any(ord(char) < 0x20 or ord(char) > 0x7E for char in text):
        message = (
            f"Build {label} string at file offset {_hex(file_offset, 5)} "
            f"contains non-printable characters"
        )
        result["error"] = message
        warnings.append(message)
        return result

    result["status"] = "ok"
    result["value"] = text
    result["length"] = len(raw)
    return result


def parse_firmware(data: bytes, source_path: str | None = None) -> dict[str, Any]:
    """Parse and validate SPV@ firmware bytes without modifying them.

    Raises FirmwareError for truncated headers, bad magic, bad user flag, or a
    truncated section table. Section range and checksum failures are reported
    in the returned report instead of raising.
    """
    header = _parse_header(data)
    errors: list[str] = []
    warnings: list[str] = [
        "Header field at offset 0 is unknown; preserved as "
        f"{header['unknown_offset0']['hex']} without interpretation."
    ]

    section_count = header["section_count"]["value"]
    sections = _parse_sections(data, section_count, errors)

    metadata_date = _resolve_metadata(
        data, header["build_date_pointer"]["value"], "date", warnings
    )
    metadata_time = _resolve_metadata(
        data, header["build_time_pointer"]["value"], "time", warnings
    )
    metadata_resolved = (
        metadata_date["status"] == "ok" and metadata_time["status"] == "ok"
    )

    sections_in_bounds = all(section["range_valid"] for section in sections)
    checksums_match = all(section["checksum"]["match"] for section in sections)
    valid = sections_in_bounds and checksums_match

    report: dict[str, Any] = {
        "format": "DC04U SPV@ firmware image",
        "ok": True,
        "valid": valid,
        "input": {
            "path": source_path,
            "size": len(data),
            "size_hex": _hex(len(data)),
            "sha256": hashlib.sha256(data).hexdigest(),
        },
        "checksum_algorithm": (
            "Byte sum of the section bytes, excluding the 4-byte checksum field "
            "of the section record itself when that field lies within the "
            "section range (observed for the CPU section at image offsets 44..47)."
        ),
        "header": header,
        "sections": sections,
        "build_metadata": {
            "date": metadata_date,
            "time": metadata_time,
            "all_resolved": metadata_resolved,
        },
        "checks": {
            "header_valid": True,
            "sections_in_bounds": sections_in_bounds,
            "checksums_match": checksums_match,
            "metadata_resolved": metadata_resolved,
            "valid": valid,
        },
        "errors": errors,
        "warnings": warnings,
    }
    return report


def analyze_file(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Read and parse a firmware file without modifying it."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise FirmwareError(
            f"Unable to read firmware file {os.fspath(path)!r}: {exc}"
        ) from exc
    return parse_firmware(data, source_path=os.fspath(path))


def _select_sections(
    report: dict[str, Any], section_names: list[str] | None
) -> list[dict[str, Any]]:
    sections = report["sections"]
    if section_names is None:
        return [section for section in sections if section["size"] > 0]

    selected: list[dict[str, Any]] = []
    selected_names: set[str] = set()
    for requested in section_names:
        if requested in selected_names:
            raise ExtractionError(
                f"Requested section {requested!r} was specified more than once"
            )
        matches = [section for section in sections if section["name"] == requested]
        if not matches:
            available = ", ".join(
                _display_text(section["name"]) for section in sections
            )
            raise ExtractionError(
                f"Requested section {requested!r} not found (available: {available})"
            )
        if len(matches) > 1:
            raise ExtractionError(
                f"Requested section {requested!r} is ambiguous ({len(matches)} records)"
            )
        selected_names.add(requested)
        selected.append(matches[0])
    return selected


def extract_sections(
    firmware_path: str | os.PathLike[str],
    output_dir: str | os.PathLike[str],
    section_names: list[str] | None = None,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract selected in-bounds sections into a new, absent directory.

    Refuses to overwrite an existing output path. Never modifies the input file.
    """
    source_path = os.fspath(firmware_path)
    output_path = os.fspath(output_dir)

    if os.path.lexists(output_path):
        raise ExtractionError(
            f"Refusing to overwrite existing output path: {output_path}"
        )

    try:
        with open(source_path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise ExtractionError(
            f"Unable to read firmware file {source_path!r}: {exc}"
        ) from exc
    if report is None:
        report = parse_firmware(data, source_path=source_path)
    elif report["input"]["sha256"] != hashlib.sha256(data).hexdigest():
        raise ExtractionError("Firmware file changed between parsing and extraction")

    selected = _select_sections(report, section_names)
    for section in selected:
        if not section["range_valid"]:
            raise ExtractionError(
                f"Refusing to extract out-of-bounds section {section['name']!r}: "
                f"{section['range_error']}"
            )
        if not SAFE_SECTION_NAME.fullmatch(section["name"]):
            raise ExtractionError(
                f"Refusing to extract section with unsafe name {section['name']!r}"
            )

    output_parent = os.path.dirname(os.path.abspath(output_path))
    if not os.path.isdir(output_parent):
        raise ExtractionError(
            f"Parent directory for output path does not exist: {output_parent}"
        )

    try:
        os.mkdir(output_path)
    except FileExistsError as exc:
        raise ExtractionError(
            f"Refusing to overwrite existing output path: {output_path}"
        ) from exc
    except OSError as exc:
        raise ExtractionError(
            f"Unable to create output directory {output_path!r}: {exc}"
        ) from exc

    created_files: list[str] = []
    extracted: list[dict[str, Any]] = []

    def cleanup_partial_output() -> None:
        for path in created_files:
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            os.rmdir(output_path)
        except OSError:
            pass

    try:
        for section in selected:
            start = section["file_offset"]
            end = start + section["size"]
            source_bytes = data[start:end]
            filename = (
                f"{section['index']:02d}_{section['name']}_"
                f"{section['load_address']:08x}_{section['size']:06x}.bin"
            )
            target = os.path.join(output_path, filename)
            if os.path.abspath(target) == os.path.abspath(source_path):
                raise ExtractionError("Refusing to overwrite the input firmware file")
            try:
                handle = open(target, "xb")
            except OSError as exc:
                raise ExtractionError(
                    f"Unable to create extracted file {target!r}: {exc}"
                ) from exc
            created_files.append(target)
            with handle:
                handle.write(source_bytes)
            with open(target, "rb") as handle:
                extracted_bytes = handle.read()
            source_sha = hashlib.sha256(source_bytes).hexdigest()
            extracted_sha = hashlib.sha256(extracted_bytes).hexdigest()
            extracted.append(
                {
                    "index": section["index"],
                    "name": section["name"],
                    "load_address_hex": section["load_address_hex"],
                    "file_offset_hex": section["file_offset_hex"],
                    "size": section["size"],
                    "size_hex": section["size_hex"],
                    "output_file": filename,
                    "output_path": target,
                    "source_sha256": source_sha,
                    "extracted_sha256": extracted_sha,
                    "digests_match": source_sha == extracted_sha,
                    "checksum_match": section["checksum"]["match"],
                }
            )
        with open(source_path, "rb") as handle:
            source_sha_after = hashlib.sha256(handle.read()).hexdigest()
    except OSError as exc:
        cleanup_partial_output()
        raise ExtractionError(f"Extraction I/O failed: {exc}") from exc
    except Exception:
        cleanup_partial_output()
        raise

    return {
        "output_dir": output_path,
        "source_image": {
            "path": source_path,
            "size": len(data),
            "sha256_before": report["input"]["sha256"],
            "sha256_after": source_sha_after,
            "unchanged": source_sha_after == report["input"]["sha256"],
        },
        "sections": extracted,
        "all_digests_match": all(item["digests_match"] for item in extracted),
    }


def _human_summary(report: dict[str, Any]) -> str:
    lines: list[str] = []
    header = report["header"]
    lines.append(f"Input: {report['input']['path']}")
    lines.append(
        f"Size: {report['input']['size']} bytes ({report['input']['size_hex']})  "
        f"SHA-256: {report['input']['sha256']}"
    )
    lines.append("Header:")
    for name, field in header.items():
        extra = f" ({field['ascii']})" if "ascii" in field else ""
        lines.append(
            f"  {name}: {field['hex']} = {field['value']} "
            f"(offset {field['offset']}){extra}"
        )
    lines.append("Sections:")
    for section in report["sections"]:
        checksum = section["checksum"]
        status = "valid" if section["range_valid"] else "OUT OF BOUNDS"
        if section["range_valid"]:
            status += ", checksum " + ("match" if checksum["match"] else "MISMATCH")
        observed = checksum["observed_hex"] or "n/a"
        lines.append(
            f"  {_display_text(section['name'])}: load {section['load_address_hex']}, "
            f"offset {section['file_offset_hex']}, size {section['size_hex']} "
            f"({section['size']}), checksum {section['stored_checksum_hex']} "
            f"(observed {observed}) [{status}]"
        )
    metadata = report["build_metadata"]
    lines.append("Build metadata:")
    for label in ("date", "time"):
        item = metadata[label]
        value = item["value"] if item["status"] == "ok" else "unknown"
        lines.append(
            f"  {label}: {value} (pointer {item['pointer_hex']}, "
            f"file offset {item['file_offset_hex']}, status {item['status']})"
        )
    lines.append(f"Valid: {report['valid']}")
    for error in report["errors"]:
        lines.append(f"ERROR: {error}")
    for warning in report["warnings"]:
        lines.append(f"WARNING: {warning}")
    extraction = report.get("extraction")
    if extraction:
        lines.append(f"Extraction: {extraction['output_dir']}")
        for item in extraction["sections"]:
            lines.append(
                f"  {_display_text(item['name'])} -> {item['output_file']} "
                f"sha256 {item['extracted_sha256']} "
                f"(match={item['digests_match']})"
            )
    if report.get("extraction_error"):
        lines.append(f"EXTRACTION ERROR: {report['extraction_error']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only DC04U SPV@ firmware parser/validator and safe section extractor"
        )
    )
    parser.add_argument("firmware", help="Path to the firmware image")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument(
        "--extract-dir",
        help="New/absent directory to receive extracted section files",
    )
    parser.add_argument(
        "--section",
        action="append",
        default=None,
        help="Section name to extract (repeatable; default all non-empty sections)",
    )
    args = parser.parse_args(argv)

    if args.section and not args.extract_dir:
        parser.error("--section requires --extract-dir")

    try:
        report = analyze_file(args.firmware)
    except FirmwareError as exc:
        if args.json:
            print(
                json.dumps(
                    {"ok": False, "valid": False, "error": str(exc)},
                    indent=2,
                )
            )
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    exit_code = 0 if report["valid"] else 1

    if args.extract_dir:
        try:
            report["extraction"] = extract_sections(
                args.firmware,
                args.extract_dir,
                section_names=args.section,
                report=report,
            )
        except ExtractionError as exc:
            report["extraction_error"] = str(exc)
            exit_code = 1

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_human_summary(report))
        if report.get("extraction_error"):
            print(f"Error: {report['extraction_error']}", file=sys.stderr)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
