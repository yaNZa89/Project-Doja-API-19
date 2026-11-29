#!/usr/bin/env python3
"""Strict structural inventory for Mascot Capsule Micro3D MTRA v5 resources.

Known segment types follow the public MascotCapsule mtratool layout. Unknown
segment types are preserved as bounded raw diagnostics; their payload is not
guessed or skipped.
"""
from __future__ import annotations

import argparse
import json
import struct
from collections import Counter
from pathlib import Path


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, size: int) -> bytes:
        if size < 0 or self.offset + size > len(self.data):
            raise ValueError(f"truncated MTRA at 0x{self.offset:x}, need {size} bytes")
        value = self.data[self.offset:self.offset + size]
        self.offset += size
        return value

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack("<H", self.take(2))[0]

    def records(self, count: int, fmt: str):
        size = struct.calcsize(fmt)
        if count > 100000:
            raise ValueError(f"unreasonable record count {count} at 0x{self.offset:x}")
        return [struct.unpack(fmt, self.take(size)) for _ in range(count)]


def parse(path: Path):
    data = path.read_bytes()
    r = Reader(data)
    magic, version = struct.unpack("<2sH", r.take(4))
    if magic != b"MT":
        raise ValueError(f"unexpected MTRA signature {magic!r}")
    if version != 5:
        raise UnsupportedVersion(version)
    num_actions, num_segments, opaque, header_word = struct.unpack("<HH16sI", r.take(24))
    if num_actions > 4096 or num_segments > 4096:
        raise ValueError("unreasonable action/segment count")

    actions = []
    segment_types = Counter()
    unknown = []
    for action_index in range(num_actions):
        action_start = r.offset
        frame_count = r.u16()
        segments = []
        for segment_index in range(num_segments):
            segment_start = r.offset
            kind = r.u8()
            segment_types[str(kind)] += 1
            segment = {"index": segment_index, "type": kind, "offset": segment_start}
            if kind == 0:
                segment["matrix_rows"] = r.records(3, "<4H")
            elif kind == 1:
                segment["identity"] = True
            elif kind == 2:
                for label, fmt in (
                    ("translation", "<4H"), ("scale", "<4H"),
                    ("rotation", "<4H"), ("roll", "<2H")
                ):
                    count = r.u16()
                    segment[label] = r.records(count, fmt)
            elif kind == 4:
                count = r.u16()
                segment["unknown4_type1"] = r.records(count, "<4H")
                count = r.u16()
                segment["unknown4_type2"] = r.records(count, "<2H")
            elif kind == 5:
                count = r.u16()
                segment["unknown5"] = r.records(count, "<4H")
            elif kind == 6:
                count = r.u16()
                segment["unknown6_type1"] = r.records(count, "<4H")
                count = r.u16()
                segment["unknown6_type2"] = r.records(count, "<4H")
                count = r.u16()
                segment["unknown6_type3"] = r.records(count, "<2H")
            else:
                diagnostic = {
                    "action": action_index,
                    "segment": segment_index,
                    "type": kind,
                    "offset": segment_start,
                    "bytes_hex": data[segment_start:min(len(data), segment_start + 96)].hex(),
                    "remaining_file_bytes": len(data) - segment_start,
                }
                unknown.append(diagnostic)
                raise UnknownSegment(diagnostic)
            segment["end_offset"] = r.offset
            segments.append(segment)
        aux_count = r.u16()
        aux = r.records(aux_count, "<3H")
        actions.append({
            "index": action_index,
            "frame_count": frame_count,
            "offset": action_start,
            "segments": segments,
            "aux": aux,
        })

    trailer_offset = r.offset
    trailer = r.take(20)
    trailing = len(data) - r.offset
    return {
        "file": path.name,
        "file_size": len(data),
        "version": version,
        "num_actions": num_actions,
        "num_segments": num_segments,
        "header_opaque_hex": opaque.hex(),
        "header_word": header_word,
        "segment_type_counts": dict(segment_types),
        "actions": actions,
        "trailer_offset": trailer_offset,
        "trailer_hex": trailer.hex(),
        "trailing_bytes": trailing,
        "fully_consumed": trailing == 0,
    }


class UnsupportedVersion(Exception):
    def __init__(self, version):
        super().__init__(f"unsupported MTRA version {version}")
        self.version = version


class UnknownSegment(Exception):
    def __init__(self, diagnostic):
        super().__init__(f"unknown segment type {diagnostic['type']} at 0x{diagnostic['offset']:x}")
        self.diagnostic = diagnostic


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    results = []
    for path in args.inputs:
        try:
            results.append({"status": "parsed", **parse(path)})
        except UnknownSegment as exc:
            results.append({"status": "partial_unknown_segment", "file": path.name,
                            "file_size": path.stat().st_size,
                            "diagnostic": exc.diagnostic, "error": str(exc)})
        except UnsupportedVersion as exc:
            results.append({"status": "unsupported_version", "file": path.name,
                            "file_size": path.stat().st_size, "version": exc.version,
                            "error": str(exc)})
        except Exception as exc:
            results.append({"status": "error", "file": path.name,
                            "file_size": path.stat().st_size, "error": str(exc)})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([
        {"file": x["file"], "status": x["status"],
         "actions": x.get("num_actions"), "segments": x.get("num_segments"),
         "segment_types": x.get("segment_type_counts"),
         "unknown": x.get("diagnostic"), "error": x.get("error")}
        for x in results
    ], indent=2))


if __name__ == "__main__":
    main()
