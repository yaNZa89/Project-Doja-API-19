from pathlib import Path
import sys

root = Path(sys.argv[1])
backend_path = root / "app/src/main/java/opendoja/host/ogl/AndroidOglHardwareBackend.java"
backend = backend_path.read_text(encoding="utf-8")

def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one source anchor, found {count}")
    return source.replace(old, new, 1)

field_anchor = "    private final float[] matrixScratch = new float[16];\n"
field_new = field_anchor + "    private final float[] extensionModelViewScratch = new float[16];\n"
if "extensionModelViewScratch" not in backend:
    backend = replace_once(backend, field_anchor, field_new, "Acrodea model-view scratch")

old_guard = """        if (ogl.usesExtensionMatrices()) {
            // The Acrodea world/camera extension is not representable with the
            // standard GLES1 matrices; let the software renderer keep it.
            return false;
        }
        boolean cpuPath = ogl.usesMatrixPalette()
                || (ogl.lightingEnabled()
                && ogl.colorMaterialTracksAmbientAndDiffuse());"""
new_guard = """        boolean extensionMatrices = ogl.usesExtensionMatrices();
        boolean matrixPalette = ogl.usesMatrixPalette();
        boolean cpuPath = matrixPalette
                || (ogl.lightingEnabled()
                && ogl.colorMaterialTracksAmbientAndDiffuse());
        if (extensionMatrices && cpuPath && !matrixPalette) {
            // CPU color-material lighting does not yet have an Acrodea extension
            // normal matrix. Preserve the known software path for this combination.
            return false;
        }"""
if "boolean extensionMatrices = ogl.usesExtensionMatrices();" not in backend:
    backend = replace_once(backend, old_guard, new_guard, "Acrodea hardware draw eligibility")

old_model_view = "        float[] modelView = cpuPath ? IDENTITY : ogl.modelViewMatrix;\n"
new_model_view = "        float[] modelView = cpuPath ? IDENTITY : nativeModelViewMatrix(ogl);\n"
if "nativeModelViewMatrix(ogl)" not in backend:
    backend = replace_once(backend, old_model_view, new_model_view, "native Acrodea model-view selection")

helper_anchor = "    private void applyViewport(OglRenderer.OglState ogl) {\n"
helper = """    private float[] nativeModelViewMatrix(OglRenderer.OglState ogl) {
        if (!ogl.usesExtensionMatrices()) {
            return ogl.modelViewMatrix;
        }
        float[] world = owner.extensionWorldMatrix();
        float[] camera = owner.extensionCameraMatrix();
        if (world == null || camera == null) {
            return ogl.modelViewMatrix;
        }
        // Acrodea software semantics are camera * world * vertex.
        multiplyMatrices(camera, world, extensionModelViewScratch);
        return extensionModelViewScratch;
    }

    private static void multiplyMatrices(float[] left, float[] right, float[] result) {
        for (int column = 0; column < 4; column++) {
            int columnOffset = column * 4;
            for (int row = 0; row < 4; row++) {
                result[columnOffset + row] =
                        left[row] * right[columnOffset]
                                + left[row + 4] * right[columnOffset + 1]
                                + left[row + 8] * right[columnOffset + 2]
                                + left[row + 12] * right[columnOffset + 3];
            }
        }
    }

"""
if "private float[] nativeModelViewMatrix(" not in backend:
    backend = replace_once(backend, helper_anchor, helper + helper_anchor, "Acrodea model-view helper")

cpu_flags_old = "        boolean lighting = ogl.lightingEnabled();\n        boolean colorArray = ogl.colorArrayEnabled && ogl.colorPointer != null;\n"
cpu_flags_new = "        boolean lighting = ogl.lightingEnabled();\n        boolean extensionMatrices = ogl.usesExtensionMatrices();\n        boolean colorArray = ogl.colorArrayEnabled && ogl.colorPointer != null;\n"
if "boolean extensionMatrices = ogl.usesExtensionMatrices();\n        boolean colorArray" not in backend:
    backend = replace_once(backend, cpu_flags_old, cpu_flags_new, "CPU Acrodea transform state")

old_transform = "            owner.transformVertex(clipScratch, eyeScratch, x, y, z, vertexIndex, false);\n"
new_transform = "            owner.transformVertex(clipScratch, eyeScratch, x, y, z, vertexIndex, extensionMatrices);\n"
if new_transform not in backend:
    backend = replace_once(backend, old_transform, new_transform, "CPU Acrodea transform flag")

backend_path.write_text(backend, encoding="utf-8")
print("Enabled native GLES1 camera*world matrix composition for Acrodea scenes; retained software fallback for CPU color-material lighting.")
