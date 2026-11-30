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
field_new = field_anchor + "    // After one unsupported hardware draw, keep the rest of this drawing batch\n    // on the software path to avoid repeated GPU readback / bitmap upload ping-pong.\n    private boolean hardwareSoftwareFallbackForBatch;\n"
if "hardwareSoftwareFallbackForBatch" not in source:
    replace_once(field_anchor, field_new, "hardware batch fallback field")

begin_old = """public final void beginDrawing() {
    host.markOpenGlesActivity();
    ogl.beginDrawing();
}"""
begin_new = """public final void beginDrawing() {
    host.markOpenGlesActivity();
    hardwareSoftwareFallbackForBatch = false;
    ogl.beginDrawing();
}"""
if "hardwareSoftwareFallbackForBatch = false;" not in source:
    replace_once(begin_old, begin_new, "drawing-batch reset")

clear_old = "    if (usesHardwareRenderer() && hardware.clear(mask)) {\n        return;\n    }"
clear_new = "    if (!hardwareSoftwareFallbackForBatch && usesHardwareRenderer() && hardware.clear(mask)) {\n        return;\n    }"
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
    boolean hardwareEligible = usesHardwareRenderer() && !hardwareSoftwareFallbackForBatch;
    if (hardwareEligible && hardware.draw(mode, first, count, indexSource)) {
        return;
    }
    if (hardwareEligible) {
        // Synchronize the last GPU result once, then keep this whole batch on
        // software. Re-entering GLES after each software fallback would force
        // another full-surface upload, and the next fallback would read it back.
        hardware.flushForReadback();
        hardwareSoftwareFallbackForBatch = true;
    } else if (!hardwareSoftwareFallbackForBatch) {
        hardware.flushForReadback();
    }
    host.onSoftwareSurfaceMutation();
    SceneTrace.onDraw(ogl, mode, first, count, indexSource);
    software.draw(mode, first, count, indexSource);
    SceneTrace.endDraw();
}"""
if "boolean hardwareEligible = usesHardwareRenderer() && !hardwareSoftwareFallbackForBatch;" not in source:
    replace_once(draw_old, draw_new, "draw fallback batch latch")

path.write_text(source, encoding="utf-8")
print("Added per-drawing-batch software fallback latch to prevent repeated GLES/CPU framebuffer handoffs.")
