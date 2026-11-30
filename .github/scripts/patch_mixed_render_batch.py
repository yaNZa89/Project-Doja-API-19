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

field_anchor = "    private final OglHardwareBackend hardware = OglHardwareBackend.create(this);\n"
field_new = field_anchor + "    // After one unsupported hardware draw, keep the rest of this drawing batch\n    // on the software path to avoid repeated GPU readback / bitmap upload ping-pong.\n    private boolean hardwareSoftwareFallbackLatchedForBatch;\n"
if "hardwareSoftwareFallbackLatchedForBatch" not in source:
    replace_once(field_anchor, field_new, "hardware batch fallback field")

begin_old = """public final void beginDrawing() {
    host.markOpenGlesActivity();
    ogl.beginDrawing();
}"""
begin_new = """public final void beginDrawing() {
    host.markOpenGlesActivity();
    hardwareSoftwareFallbackSeenForBatch = false;
    hardwareSoftwareFallbackLatchedForBatch = false;
    ogl.beginDrawing();
}"""
if "hardwareSoftwareFallbackLatchedForBatch = false;" not in source:
    replace_once(begin_old, begin_new, "drawing-batch reset")

clear_old = "    if (usesHardwareRenderer() && hardware.clear(mask)) {\n        return;\n    }"
clear_new = "    if (!hardwareSoftwareFallbackLatchedForBatch && usesHardwareRenderer() && hardware.clear(mask)) {\n        return;\n    }"
if clear_new not in source:
    replace_once(clear_old, clear_new, "clear fallback batch latch")

draw_old = """private void drawOgl(int mode, int first, int count, OglIndexSource indexSource) {
    if (ogl.vertexPointer == null || count <= 0) {
        return;
    }
    if (usesHardwareRenderer() && hardware.draw(mode, first, count, indexSource)) {
        return;
    }
    hardware.flushForReadback();
    host.onSoftwareSurfaceMutation();
    SceneTrace.onDraw(ogl, mode, first, count, indexSource);
    software.draw(mode, first, count, indexSource);
    SceneTrace.endDraw();
}"""
draw_new = """private void drawOgl(int mode, int first, int count, OglIndexSource indexSource) {
    if (ogl.vertexPointer == null || count <= 0) {
        return;
    }
    boolean hardwareEligible = usesHardwareRenderer() && !hardwareSoftwareFallbackLatchedForBatch;
    if (hardwareEligible && hardware.draw(mode, first, count, indexSource)) {
        return;
    }
    if (hardwareEligible) {
        // Allow one isolated fallback and one possible return to GLES. If a
        // second draw also falls back, stop ping-ponging for the rest of the batch.
        hardware.flushForReadback();
        if (hardwareSoftwareFallbackSeenForBatch) {
            hardwareSoftwareFallbackLatchedForBatch = true;
        }
        hardwareSoftwareFallbackSeenForBatch = true;
    } else if (!hardwareSoftwareFallbackLatchedForBatch) {
        hardware.flushForReadback();
    }
    host.onSoftwareSurfaceMutation();
    SceneTrace.onDraw(ogl, mode, first, count, indexSource);
    software.draw(mode, first, count, indexSource);
    SceneTrace.endDraw();
}"""
if "boolean hardwareEligible = usesHardwareRenderer() && !hardwareSoftwareFallbackLatchedForBatch;" not in source:
    replace_once(draw_old, draw_new, "draw fallback batch latch")

path.write_text(source, encoding="utf-8")
print("Added per-drawing-batch software fallback latch to prevent repeated GLES/CPU framebuffer handoffs.")
