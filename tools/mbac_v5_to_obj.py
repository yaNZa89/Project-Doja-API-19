#!/usr/bin/env python3
"""Decode the Monster Hunter i MBAC v5 geometry subset into Wavefront OBJ.

Implements vertexformat=2, normalformat=0/2, polygonformat=3 with textured
T3/T4 polygons, and boneformat=1. Unsupported MBAC variants fail explicitly.
"""
from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path


class BitReader:
    def __init__(self, data: bytes, offset: int):
        self.data = data
        self.pos = offset
        self.buffer = 0
        self.available = 0

    def read(self, width: int) -> int:
        while self.available < width:
            if self.pos >= len(self.data):
                raise ValueError("truncated MBAC bitstream")
            self.buffer |= self.data[self.pos] << self.available
            self.available += 8
            self.pos += 1
        value = self.buffer & ((1 << width) - 1)
        self.buffer >>= width
        self.available -= width
        return value

    def signed(self, width: int) -> int:
        value = self.read(width)
        if value & (1 << (width - 1)):
            value -= 1 << width
        return value


def multiply_matrix(a, b):
    result = []
    for row in range(3):
        base = row * 4
        for col in range(3):
            result.append(
                (a[base] * b[col] + a[base + 1] * b[4 + col] +
                 a[base + 2] * b[8 + col]) / 4096.0
            )
        result.append(
            (a[base] * b[3] + a[base + 1] * b[7] +
             a[base + 2] * b[11]) / 4096.0 + a[base + 3]
        )
    return tuple(result)


IDENTITY = (4096, 0, 0, 0, 0, 4096, 0, 0, 0, 0, 4096, 0)


def decode(data: bytes):
    if len(data) < 26:
        raise ValueError("file is too short for an MBAC v5 header")
    magic, version = struct.unpack_from("<HH", data, 0)
    if magic != 0x424D or version != 5:
        raise ValueError("expected Mascot Capsule MBAC version 5")
    vertex_format, normal_format, polygon_format, bone_format = struct.unpack_from("<BBBB", data, 4)
    if vertex_format != 2 or normal_format not in (0, 2) or polygon_format != 3 or bone_format != 1:
        raise ValueError(
            "unsupported formats: vertex=%d normal=%d polygon=%d bone=%d" %
            (vertex_format, normal_format, polygon_format, bone_format)
        )

    num_vertices, num_t3, num_t4, num_bones = struct.unpack_from("<HHHH", data, 8)
    num_f3, num_f4, material_count, material_records, num_colors = struct.unpack_from("<HHHHH", data, 16)
    pos = 26

    # Version-5 material/texture metadata block. Its semantics are not needed
    # to recover geometry, but its documented fixed-size records are skipped.
    for _ in range(material_records):
        pos += 4 + material_count * 4
    if pos > len(data):
        raise ValueError("truncated material metadata")
    if num_f3 or num_f4:
        raise ValueError("this converter currently supports T3/T4-only MBAC geometry")

    vertices = []
    reader = BitReader(data, pos)
    magnitudes = (8, 10, 13, 16)
    while len(vertices) < num_vertices:
        block = reader.read(8)
        magnitude = block >> 6
        count = (block & 0x3F) + 1
        width = magnitudes[magnitude]
        for _ in range(count):
            vertices.append((reader.signed(width), reader.signed(width), reader.signed(width)))
    if len(vertices) != num_vertices:
        raise ValueError("vertex blocks exceed declared vertex count")
    pos = reader.pos

    # Normals are decoded for structural validation; OBJ export uses geometry
    # vertices and UVs because this resource's polygon data has no normal indices.
    if normal_format == 2:
        reader = BitReader(data, pos)
        for _ in range(num_vertices):
            x = reader.signed(7)
            if x == -64:
                reader.read(3)
            else:
                reader.signed(7)
                reader.read(1)
        pos = reader.pos

    faces = []
    if num_t3 + num_t4:
        reader = BitReader(data, pos)
        unknown_width = reader.read(8)
        index_width = reader.read(8)
        uv_width = reader.read(8)
        reader.read(8)  # currently undocumented field
        if index_width < 1 or uv_width < 1 or unknown_width > 16:
            raise ValueError("invalid polygon bit widths")
        for _ in range(num_t3):
            reader.read(unknown_width)
            indices = tuple(reader.read(index_width) for _ in range(3))
            uvs = tuple((reader.read(uv_width), reader.read(uv_width)) for _ in range(3))
            faces.append((indices, uvs))
        for _ in range(num_t4):
            reader.read(unknown_width)
            indices = tuple(reader.read(index_width) for _ in range(4))
            uvs = tuple((reader.read(uv_width), reader.read(uv_width)) for _ in range(4))
            faces.append((indices, uvs))
        pos = reader.pos

    bones = []
    total_bone_vertices = 0
    world_matrices = []
    for bone_index in range(num_bones):
        if pos + 28 > len(data):
            raise ValueError("truncated bone table")
        vertex_count, parent = struct.unpack_from("<Hh", data, pos)
        pos += 4
        matrix = struct.unpack_from("<12h", data, pos)
        pos += 24
        if parent == -1:
            parent_matrix = IDENTITY
        elif 0 <= parent < bone_index:
            parent_matrix = world_matrices[parent]
        else:
            raise ValueError("invalid bone parent index %d at bone %d" % (parent, bone_index))
        world = multiply_matrix(parent_matrix, matrix)
        bones.append((vertex_count, parent, total_bone_vertices, total_bone_vertices + vertex_count))
        world_matrices.append(world)
        total_bone_vertices += vertex_count
    if total_bone_vertices != num_vertices:
        raise ValueError("bone vertex ranges do not cover the declared vertex count")

    skinned = [None] * num_vertices
    for matrix, bone in zip(world_matrices, bones):
        _, _, start, end = bone
        for index in range(start, end):
            x, y, z = vertices[index]
            skinned[index] = (
                (matrix[0] * x + matrix[1] * y + matrix[2] * z) // 4096 + matrix[3],
                (matrix[4] * x + matrix[5] * y + matrix[6] * z) // 4096 + matrix[7],
                (matrix[8] * x + matrix[9] * y + matrix[10] * z) // 4096 + matrix[11],
            )

    for indices, _ in faces:
        if any(index >= num_vertices for index in indices):
            raise ValueError("polygon references a vertex outside the vertex table")

    trailer = data[pos:pos + 20]
    if len(trailer) != 20:
        raise ValueError("missing 20-byte MBAC trailer")
    return {
        "vertices": skinned,
        "faces": faces,
        "skeleton": [
            {
                "index": index,
                "vertex_start": bone[2],
                "vertex_end": bone[3],
                "vertex_count": bone[0],
                "parent": bone[1],
                "world_matrix_12_12": list(world_matrices[index]),
            }
            for index, bone in enumerate(bones)
        ],
        "counts": {
            "vertices": num_vertices,
            "triangles": num_t3,
            "quads": num_t4,
            "bones": num_bones,
            "material_records": material_records,
            "material_count": material_count,
        },
        "trailer_hex": trailer.hex(),
        "bytes_consumed": pos + 20,
        "file_size": len(data),
    }


def write_obj(model, path: Path):
    vertices = model["vertices"]
    faces = model["faces"]
    with path.open("w", encoding="utf-8", newline="\n") as output:
        output.write("# Converted from Mascot Capsule MBAC v5\n")
        for x, y, z in vertices:
            output.write("v %.6f %.6f %.6f\n" % (x, y, z))
        uv_index = 1
        for _, uvs in faces:
            for u, v in uvs:
                output.write("vt %d %d\n" % (u, v))
        uv_index = 1
        for indices, uvs in faces:
            if len(indices) == 3:
                order = (0, 1, 2)
            else:
                # Match the established MBAC-to-OBJ quad winding correction.
                order = (0, 1, 3, 2)
            refs = []
            for corner in order:
                refs.append("%d/%d" % (indices[corner] + 1, uv_index + corner))
            output.write("f " + " ".join(refs) + "\n")
            uv_index += len(uvs)


def main():
    parser = argparse.ArgumentParser(description="Convert Mascot Capsule MBAC v5 T3/T4 geometry to OBJ")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    model = decode(args.input.read_bytes())
    write_obj(model, args.output)
    xs = [v[0] for v in model["vertices"]]
    ys = [v[1] for v in model["vertices"]]
    zs = [v[2] for v in model["vertices"]]
    report = {
        **model["counts"],
        "bounds": {"x": [min(xs), max(xs)], "y": [min(ys), max(ys)], "z": [min(zs), max(zs)]},
        "obj": str(args.output),
        "bytes_consumed": model["bytes_consumed"],
        "file_size": model["file_size"],
    }
    report_path = args.output.with_suffix(".mesh.json")
    report_path.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    skeleton_path = args.output.with_suffix(".skeleton.json")
    skeleton_path.write_text(json.dumps({
        "format": "MBAC-v5 bone hierarchy",
        "coordinate_note": "World matrices are fixed-point 12.12; vertex ranges index the original MBAC vertex table.",
        "bones": model["skeleton"],
    }, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({**report, "skeleton": str(skeleton_path)}, indent=2))


if __name__ == "__main__":
    main()
