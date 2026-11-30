from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one source anchor, found {count}")
    source = source.replace(old, new, 1)

field_anchor = "    private int[] rasterPixels;\n"
field_new = field_anchor + "    // Per-render cache: MBAC polygons share vertex indices, so transform each model vertex once.\n    private float[] uiFigureTransformedVertices = new float[0];\n    private int[] uiFigureTransformStamps = new int[0];\n    private int uiFigureTransformEpoch;\n"
if "uiFigureTransformedVertices" not in source:
    replace_once(field_anchor, field_new, "figure transformed-vertex cache fields")

model_anchor = """        float[] vertices = figure.vertices();
        List<ProjectedPolygon> projected = new ArrayList<>();"""
model_new = """        float[] vertices = figure.vertices();
        int modelVertexCount = vertices.length / 3;
        if (uiFigureTransformedVertices.length < vertices.length) {
            uiFigureTransformedVertices = Arrays.copyOf(uiFigureTransformedVertices, vertices.length);
        }
        if (uiFigureTransformStamps.length < modelVertexCount) {
            uiFigureTransformStamps = Arrays.copyOf(uiFigureTransformStamps, modelVertexCount);
        }
        if (++uiFigureTransformEpoch == 0) {
            Arrays.fill(uiFigureTransformStamps, 0);
            uiFigureTransformEpoch = 1;
        }
        int transformEpoch = uiFigureTransformEpoch;
        List<ProjectedPolygon> projected = new ArrayList<>();"""
if "int modelVertexCount = vertices.length / 3;" not in source:
    replace_once(model_anchor, model_new, "figure transform cache initialization")

old_loop = """            for (int i = 0; i < indices.length; i++) {
                int index = indices[i] * 3;
                float[] point = transformPoint(transform, vertices[index] * vertexScale, vertices[index + 1] * vertexScale, vertices[index + 2] * vertexScale);
                int destination = i * 3;
                transformed[destination] = point[0];
                transformed[destination + 1] = point[1];
                transformed[destination + 2] = point[2];
            }"""
new_loop = """            for (int i = 0; i < indices.length; i++) {
                int vertexIndex = indices[i];
                int index = vertexIndex * 3;
                if (uiFigureTransformStamps[vertexIndex] != transformEpoch) {
                    transformPointInto(transform,
                            vertices[index] * vertexScale,
                            vertices[index + 1] * vertexScale,
                            vertices[index + 2] * vertexScale,
                            uiFigureTransformedVertices, index);
                    uiFigureTransformStamps[vertexIndex] = transformEpoch;
                }
                int destination = i * 3;
                transformed[destination] = uiFigureTransformedVertices[index];
                transformed[destination + 1] = uiFigureTransformedVertices[index + 1];
                transformed[destination + 2] = uiFigureTransformedVertices[index + 2];
            }"""
if "uiFigureTransformStamps[vertexIndex] != transformEpoch" not in source:
    replace_once(old_loop, new_loop, "shared MBAC vertex transform cache")

helper_anchor = "    private static float[] transformPoint(float[] matrix, float x, float y, float z) {\n"
helper = """    private static void transformPointInto(float[] matrix, float x, float y, float z,
                                           float[] destination, int offset) {
        destination[offset] = matrix[0] * x + matrix[1] * y + matrix[2] * z + matrix[3];
        destination[offset + 1] = matrix[4] * x + matrix[5] * y + matrix[6] * z + matrix[7];
        destination[offset + 2] = matrix[8] * x + matrix[9] * y + matrix[10] * z + matrix[11];
    }

"""
if "private static void transformPointInto(" not in source:
    replace_once(helper_anchor, helper + helper_anchor, "allocation-free figure vertex transform helper")


polygon_scratch_anchor = "    private int[] rasterPixels;\\n"
polygon_scratch_new = polygon_scratch_anchor + "    // Reused per-polygon transform workspace; projected polygons copy only final screen data.\\n    private float[] uiFigurePolygonScratch = new float[0];\\n"
if "uiFigurePolygonScratch" not in source:
    replace_once(polygon_scratch_anchor, polygon_scratch_new, "figure polygon scratch field")

old_alloc = """            int[] indices = polygon.indices();
            float[] transformed = new float[indices.length * 3];
            for (int i = 0; i < indices.length; i++) {"""
new_alloc = """            int[] indices = polygon.indices();
            int transformedLength = indices.length * 3;
            if (uiFigurePolygonScratch.length < transformedLength) {
                uiFigurePolygonScratch = Arrays.copyOf(uiFigurePolygonScratch, transformedLength);
            }
            float[] transformed = uiFigurePolygonScratch;
            for (int i = 0; i < indices.length; i++) {"""
if "float[] transformed = uiFigurePolygonScratch;" not in source:
    replace_once(old_alloc, new_alloc, "reuse per-polygon transform workspace")

clip_anchor = """        if (count < 3) {
            return null;
        }
        float[] clippedPoints = new float[Math.max(18, (count * 2 + 2) * 3)];"""
clip_new = """        if (count < 3) {
            return null;
        }
        // Most model polygons are already inside each clip plane. Avoid allocating
        // and copying four arrays per polygon when clipping does not change coverage.
        boolean allInside = true;
        for (int i = 0; i < count; i++) {
            if (planeDistance(points[i * 3], points[i * 3 + 1], points[i * 3 + 2],
                    ax, ay, az, aw) < 0f) {
                allInside = false;
                break;
            }
        }
        if (allInside) {
            return new ClippedPolygon(points, textureCoords, vertexModulationColors);
        }
        float[] clippedPoints = new float[Math.max(18, (count * 2 + 2) * 3)];"""
if "boolean allInside = true;" not in source:
    replace_once(clip_anchor, clip_new, "clip-plane no-allocation fast path")

path.write_text(source, encoding="utf-8")
print("Added per-figure indexed-vertex transform caching to the DoJa 3D software renderer.")
