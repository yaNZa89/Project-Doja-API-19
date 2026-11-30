from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one source anchor, found {count}")
    source = source.replace(old, new, 1)

field_anchor = "    private final float[][] cpuTexCoords = {new float[0], new float[0]};\n"
fields = field_anchor + """    // Reuse CPU-skinning scratch and memoize repeated indexed vertices within one draw.
    private final boolean[] cpuUnitHasTexCoords = new boolean[UNIT_COUNT];
    private int[] cpuVertexCacheStamp = new int[0];
    private int[] cpuVertexCacheSlot = new int[0];
    private int cpuVertexCacheEpoch;
"""
if "cpuVertexCacheStamp" not in source:
    replace_once(field_anchor, fields, "CPU texture scratch fields")

old_flags = "        boolean[] unitHasTexCoords = new boolean[UNIT_COUNT];\n        long loopStartNanos = System.nanoTime();"
new_flags = """        boolean[] unitHasTexCoords = cpuUnitHasTexCoords;
        java.util.Arrays.fill(unitHasTexCoords, false);
        int cacheMaxIndex = -1;
        if (indexSource != null) {
            for (int i = 0; i < vertexCount; i++) {
                int index = indexSource.indexAt(i);
                if (index < 0) {
                    cacheMaxIndex = -1;
                    break;
                }
                if (index > cacheMaxIndex) cacheMaxIndex = index;
            }
        }
        int cacheEpoch = beginCpuVertexCache(cacheMaxIndex);
        long loopStartNanos = System.nanoTime();"""
if "boolean[] unitHasTexCoords = new boolean[UNIT_COUNT];" in source:
    replace_once(old_flags, new_flags, "reusable texture-coordinate flags")

loop_anchor = """            if (vertexIndex < 0) {
                noteDrawFallback("cpu negative vertex index=" + vertexIndex + " i=" + i + " count=" + count);
                return false;
            }
            float x = owner.readArrayComponent(ogl.vertexPointer, vertexIndex, 0);"""
loop_replacement = """            if (vertexIndex < 0) {
                noteDrawFallback("cpu negative vertex index=" + vertexIndex + " i=" + i + " count=" + count);
                return false;
            }
            if (cacheEpoch != 0 && vertexIndex < cpuVertexCacheStamp.length
                    && cpuVertexCacheStamp[vertexIndex] == cacheEpoch) {
                int cachedSlot = cpuVertexCacheSlot[vertexIndex];
                System.arraycopy(cpuPositions, cachedSlot * 3, cpuPositions, i * 3, 3);
                System.arraycopy(cpuColors, cachedSlot * 4, cpuColors, i * 4, 4);
                for (int unit = 0; unit < UNIT_COUNT; unit++) {
                    if (unitHasTexCoords[unit]) {
                        System.arraycopy(cpuTexCoords[unit], cachedSlot * 4,
                                cpuTexCoords[unit], i * 4, 4);
                    }
                }
                continue;
            }
            float x = owner.readArrayComponent(ogl.vertexPointer, vertexIndex, 0);"""
if "cpuVertexCacheStamp[vertexIndex] == cacheEpoch" not in source:
    replace_once(loop_anchor, loop_replacement, "CPU skinning vertex loop")

store_anchor = """                cpuTexCoords[unit][texOffset + 3] = q;
            }
        }

        cpuPositionScratch.putFloats(cpuPositions, 0, vertexCount * 3);"""
store_replacement = """                cpuTexCoords[unit][texOffset + 3] = q;
            }
            if (cacheEpoch != 0) {
                cpuVertexCacheStamp[vertexIndex] = cacheEpoch;
                cpuVertexCacheSlot[vertexIndex] = i;
            }
        }

        cpuPositionScratch.putFloats(cpuPositions, 0, vertexCount * 3);"""
if "cpuVertexCacheSlot[vertexIndex] = i;" not in source:
    replace_once(store_anchor, store_replacement, "end of CPU vertex processing loop")

helper_anchor = "    private int readPrimaryColor(int vertexIndex) {"
helper = """    private int beginCpuVertexCache(int maxIndex) {
        // DoJa index arrays are unsigned 16-bit. Keep the cache bounded to that domain.
        if (maxIndex < 0 || maxIndex > 65535) return 0;
        int required = maxIndex + 1;
        if (cpuVertexCacheStamp.length < required) {
            int capacity = Math.max(required, Math.min(65536,
                    Math.max(64, cpuVertexCacheStamp.length * 2)));
            cpuVertexCacheStamp = java.util.Arrays.copyOf(cpuVertexCacheStamp, capacity);
            cpuVertexCacheSlot = java.util.Arrays.copyOf(cpuVertexCacheSlot, capacity);
        }
        if (++cpuVertexCacheEpoch == 0) {
            java.util.Arrays.fill(cpuVertexCacheStamp, 0);
            cpuVertexCacheEpoch = 1;
        }
        return cpuVertexCacheEpoch;
    }

"""
if "private int beginCpuVertexCache(int maxIndex)" not in source:
    replace_once(helper_anchor, helper + helper_anchor, "CPU color helper insertion")

path.write_text(source, encoding="utf-8")
print("Added indexed-vertex reuse in CPU skinning; repeated vertex transforms are now reused within each indexed draw.")
