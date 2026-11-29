#!/usr/bin/env python3
"""Read-only inventory of Monster Hunter i DoJa assets, including the SP container."""
from __future__ import annotations
import io, json, re, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "test-assets"
OUT = ROOT / "mhi-asset-report"
OUT.mkdir(exist_ok=True)

def printable_runs(data: bytes, minimum: int = 4):
    return [m.group().decode("ascii", "replace") for m in re.finditer(rb"[ -~]{%d,}" % minimum, data)]

def signature(data: bytes):
    if data.startswith(b"MB\x05\x00"): return "Mascot Capsule MBAC v5"
    if data.startswith(b"MT\x05\x00"): return "Mascot Capsule MTRA v5"
    if data.startswith(b"PK\x03\x04"): return "ZIP/JAR"
    if data.startswith(b"\x89PNG\r\n\x1a\n"): return "PNG"
    if data.startswith(b"\xff\xd8\xff"): return "JPEG"
    if data.startswith(b"BM"): return "BMP"
    if data.startswith((b"GIF87a", b"GIF89a")): return "GIF"
    return "unknown"

def parse_class_file(name: str, data: bytes):
    """Read JVM class metadata without executing bytecode."""
    import struct
    if len(data) < 10 or data[:4] != bytes.fromhex("cafebabe"): return None
    pos = 4
    minor, major, count = struct.unpack_from(">HHH", data, pos); pos += 6
    cp = [None] * count
    i = 1
    while i < count:
        tag = data[pos]; pos += 1
        if tag == 1:
            n = struct.unpack_from(">H", data, pos)[0]; pos += 2
            cp[i] = (tag, data[pos:pos+n].decode("utf-8", "replace")); pos += n
        elif tag in (3, 4): cp[i] = (tag, data[pos:pos+4].hex()); pos += 4
        elif tag in (5, 6): cp[i] = (tag, data[pos:pos+8].hex()); pos += 8; i += 1
        elif tag in (7, 8, 16, 19, 20): cp[i] = (tag, struct.unpack_from(">H", data, pos)[0]); pos += 2
        elif tag in (9, 10, 11, 12, 17, 18): cp[i] = (tag, struct.unpack_from(">HH", data, pos)); pos += 4
        elif tag == 15: cp[i] = (tag, data[pos], struct.unpack_from(">H", data, pos+1)[0]); pos += 3
        else: return {"error": "unknown constant-pool tag %d" % tag, "offset": pos-1}
        i += 1
    def utf(idx):
        x = cp[idx] if 0 < idx < len(cp) else None
        return x[1] if x and x[0] == 1 else "#%d" % idx
    flags, this_idx, super_idx = struct.unpack_from(">HHH", data, pos); pos += 6
    this = cp[this_idx]; sup = cp[super_idx] if super_idx else None
    class_name = utf(this[1]) if this and this[0] == 7 else name
    super_name = utf(sup[1]) if sup and sup[0] == 7 else None
    ninterfaces = struct.unpack_from(">H", data, pos)[0]; pos += 2
    interfaces = []
    for _ in range(ninterfaces):
        idx = struct.unpack_from(">H", data, pos)[0]; pos += 2
        interfaces.append(utf(cp[idx][1]) if cp[idx] and cp[idx][0] == 7 else "#%d" % idx)
    def read_members():
        nonlocal pos
        n = struct.unpack_from(">H", data, pos)[0]; pos += 2
        out = []
        for _ in range(n):
            access, ni, di, na = struct.unpack_from(">HHHH", data, pos); pos += 8
            attrs = []
            for _ in range(na):
                ai, length = struct.unpack_from(">HI", data, pos); pos += 6
                attrs.append(utf(ai)); pos += length
            out.append({"name": utf(ni), "descriptor": utf(di), "access": hex(access), "attributes": attrs})
        return out
    fields, methods = read_members(), read_members()
    refs = sorted(set(utf(x[1]) for x in cp if x and x[0] == 7))
    return {"class_name": class_name, "super_class": super_name, "interfaces": interfaces,
            "major_version": major, "minor_version": minor, "constant_pool_count": count,
            "referenced_classes": refs, "fields": fields, "methods": methods}

def inspect_blob(name: str, data: bytes):
    hits = {}
    for token in (b"MTRA", b"Figure", b"figure", b"Skeleton", b"Animation", b"Model"):
        positions = [m.start() for m in re.finditer(re.escape(token), data)]
        if positions: hits[token.decode("ascii")] = positions[:100]
    mbac_offsets = [m.start() for m in re.finditer(re.escape(b"MB\x05\x00"), data)]
    return {"name": name, "size": len(data), "signature": signature(data),
            "header_hex": data[:64].hex(" "), "ascii_strings": printable_runs(data)[:250],
            "marker_offsets": hits, "mbac_v5_offsets": mbac_offsets[:100]}

def read_sp_container(data: bytes):
    for match in re.finditer(re.escape(b"PK\x03\x04"), data):
        offset = match.start()
        try:
            with zipfile.ZipFile(io.BytesIO(data[offset:])) as archive:
                bad = archive.testzip()
                if bad: continue
                entries = []
                for info in archive.infolist():
                    payload = archive.read(info.filename)
                    entries.append(inspect_blob(info.filename, payload))
                    if info.filename.lower().endswith(".mtra"):
                        (OUT / info.filename).write_bytes(payload)
                return {"valid": True, "zip_offset": offset,
                        "entry_count": len(entries), "entries": entries}
        except (zipfile.BadZipFile, OSError, EOFError):
            continue
    return {"valid": False, "zip_offset": None, "entry_count": 0, "entries": []}

def scan_embedded_archives(source_name: str, data: bytes):
    """Extract standalone ZIP local-file payloads embedded in opaque JAR resources."""
    import struct, zlib
    found = []
    extracted_dir = OUT / "extracted-assets"
    for match in re.finditer(re.escape(b"PK\x03\x04"), data):
        offset = match.start()
        if offset + 30 > len(data):
            continue
        try:
            sig, needed, flags, method, mtime, mdate, crc, compressed, size, name_len, extra_len = struct.unpack_from(
                "<IHHHHHIIIHH", data, offset)
        except struct.error:
            continue
        if sig != 0x04034B50 or flags & 0x08 or method not in (0, 8):
            continue
        name_start = offset + 30
        data_start = name_start + name_len + extra_len
        data_end = data_start + compressed
        if data_end > len(data):
            continue
        name = data[name_start:name_start + name_len].decode("utf-8", "replace")
        packed = data[data_start:data_end]
        try:
            payload = packed if method == 0 else zlib.decompress(packed, -15)
        except zlib.error:
            continue
        if len(payload) != size or (zlib.crc32(payload) & 0xffffffff) != crc:
            continue
        item = inspect_blob(name, payload)
        item["source_resource"] = source_name
        item["zip_offset"] = offset
        item["compressed_size"] = compressed
        if name.lower().endswith((".mbac", ".bmp", ".mtra")):
            extracted_dir.mkdir(exist_ok=True)
            output_name = f"{Path(source_name).stem}__{offset:05d}__{Path(name).name}"
            (extracted_dir / output_name).write_bytes(payload)
            item["exported_file"] = output_name
        found.append({
            "source_resource": source_name,
            "zip_offset": offset,
            "entry_count": 1,
            "entries": [item]
        })
    return found

def parse_mtra_header(data: bytes):
    """Identify the common Mascot Capsule MTRA v5 animation header."""
    import struct
    if len(data) < 28 or data[:2] != b"MT":
        return {"recognized": False, "reason": "missing MT signature or truncated header"}
    magic, version, num_actions, num_segments, opaque, trailing = struct.unpack_from("<2sHHH16sI", data, 0)
    return {
        "recognized": True,
        "magic": magic.decode("ascii"),
        "version": version,
        "num_actions": num_actions,
        "num_segments": num_segments,
        "opaque_header_bytes": opaque.hex(),
        "trailing_header_u32": trailing,
        "remaining_bytes_after_header": len(data) - 28,
        "interpretation": "Mascot Capsule animation resource; not MBAC mesh geometry"
    }

def main():
    jam, jar, sp = (ASSETS / n for n in ("mhi_9.jam", "mhi_9.jar", "mhi_9.sp"))
    missing = [p.name for p in (jam, jar, sp) if not p.is_file()]
    if missing: raise SystemExit("Missing required test assets: " + ", ".join(missing))
    jam_bytes = jam.read_bytes()
    jam_text = None
    for encoding in ("utf-8", "shift_jis", "windows-1252", "latin-1"):
        try:
            jam_text = jam_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            pass
    jar_report = []
    embedded_jar_archives = []
    with zipfile.ZipFile(jar) as archive:
        bad = archive.testzip()
        if bad: raise SystemExit(f"JAR CRC failure in entry: {bad}")
        for info in archive.infolist():
            payload = archive.read(info.filename)
            item = inspect_blob(info.filename, payload)
            embedded_jar_archives.extend(scan_embedded_archives(info.filename, payload))
            if b".mbac" in payload.lower():
                raw_dir = OUT / "raw"
                raw_dir.mkdir(exist_ok=True)
                (raw_dir / info.filename.replace("/", "_")).write_bytes(payload)
            item["compressed_size"] = info.compress_size
            item["compression_method"] = info.compress_type
            if info.filename.endswith(".class"):
                item["class_metadata"] = parse_class_file(info.filename, archive.read(info.filename))
            jar_report.append(item)
    sp_bytes = sp.read_bytes()
    sp_report = inspect_blob(sp.name, sp_bytes)
    embedded_sp = read_sp_container(sp_bytes)
    extracted_mtra = OUT / "m_pc1.mtra"
    mtra_header = parse_mtra_header(extracted_mtra.read_bytes()) if extracted_mtra.is_file() else None
    report = {"purpose": "read-only structural inventory; no proprietary format assumptions",
              "inputs": {p.name: p.stat().st_size for p in (jam, jar, sp)},
              "jam": {"decoded_text": jam_text, "raw_hex": jam_bytes[:256].hex(" ")},
              "jar": {"entry_count": len(jar_report), "entries": jar_report},
              "sp": sp_report, "embedded_sp_archive": embedded_sp, "mtra_header": mtra_header,
              "embedded_jar_archives": embedded_jar_archives}
    (OUT / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# Monster Hunter i asset inventory", "", "Generated by the read-only asset inspection workflow.",
             "", "## Inputs", ""]
    for name, size in report["inputs"].items(): lines.append(f"- {name} — {size:,} bytes")
    lines += ["", "## JAM metadata", "", jam_text or "(no supported text decoding)",
              "", "## JAR entries", "", "| Entry | Bytes | Signature |", "|---|---:|---|"]
    for item in jar_report:
        lines.append(f"| {item['name']} | {item['size']:,} | {item['signature']} |")
    lines += ["", "## Java class metadata", ""]
    for item in jar_report:
        meta = item.get("class_metadata")
        if meta:
            lines.append("### " + meta["class_name"])
            lines.append("- Superclass: %s; class-file version: %s.%s" % (meta["super_class"], meta["major_version"], meta["minor_version"]))
            lines.append("- Interfaces: " + (", ".join(meta["interfaces"]) or "(none)"))
            lines.append("- Fields: %d; methods: %d" % (len(meta["fields"]), len(meta["methods"])))
            lines.append("- Referenced classes: " + ", ".join(meta["referenced_classes"][:80]))
            lines.append("- Methods: " + ", ".join(x["name"] + x["descriptor"] for x in meta["methods"]))
            lines.append("")
    lines += ["", "## SP header", "", f"- Signature: {sp_report['signature']}",
              f"- First 64 bytes: {sp_report['header_hex']}",
              f"- Embedded ZIP valid: {embedded_sp['valid']}",
              f"- Embedded ZIP offset: {embedded_sp['zip_offset']}",
              "", "## SP embedded entries", "", "| Entry | Bytes | Signature |", "|---|---:|---|"]
    for item in embedded_sp["entries"]:
        lines.append(f"| {item['name']} | {item['size']:,} | {item['signature']} |")
    if mtra_header:
        lines += ["", "## MTRA format identification", "",
                  f"- Recognized: {mtra_header['recognized']}",
                  f"- Version: {mtra_header['version']}",
                  f"- Actions: {mtra_header['num_actions']}",
                  f"- Segments per action: {mtra_header['num_segments']}",
                  "- Role: animation resource, not MBAC mesh geometry.",
                  "- Full keyframe decoding is not yet validated; the upstream community parser documents additional segment types that remain incomplete.",
                  ""]
    lines += ["", "## MBAC v5 geometry candidates", ""]
    mbac_blobs = [("JAR/" + x["name"], x) for x in jar_report]
    mbac_blobs += [("SP/" + x["name"], x) for x in embedded_sp["entries"]]
    for container in embedded_jar_archives:
        mbac_blobs += [(container["source_resource"] + "/" + x["name"], x) for x in container["entries"]]
    candidates = [(label, x) for label, x in mbac_blobs
                  if x.get("signature") == "Mascot Capsule MBAC v5"
                  or x.get("mbac_v5_offsets")]
    if candidates:
        for label, item in candidates:
            lines.append(f"- {label}: {item['size']:,} bytes; {item['signature']}")
    else:
        lines.append("- No MBAC v5 resource found in scanned entries or nested ZIP archives.")
    lines += ["", "## Candidate model/animation markers", ""]
    all_blobs = [("SP", sp_report)] + [(x["name"], x) for x in jar_report]
    all_blobs += [("SP/" + x["name"], x) for x in embedded_sp["entries"]]
    for label, blob in all_blobs:
        if blob["marker_offsets"]:
            lines.append(f"- {label}: " + ", ".join(
                f"{key} at {positions[:12]}" for key, positions in blob["marker_offsets"].items()))
    lines += ["", "> Marker hits are leads only, not proof of a decoded model format.", ""]
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Inspected {len(jar_report)} JAR entries and {embedded_sp['entry_count']} SP entries.")

if __name__ == "__main__":
    main()
