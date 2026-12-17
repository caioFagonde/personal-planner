package io.ascend.app.ar

/**
 * Screen-space decluttering for AR labels.
 *
 * Labels are placed nearest-first. Each tries vertical slots above its anchor point
 * (0, 1, 2, ... card heights up) and takes the first that does not overlap an already
 * placed card. A label keeps last frame's slot whenever it is still free (hysteresis),
 * so cards do not hop between slots as the view moves. Labels with no free slot collapse
 * to their anchor dot.
 */
class LabelLayout(private val maxSlots: Int = 4, private val margin: Float = 6f) {
    data class Request(val id: String, val anchorX: Float, val anchorY: Float, val width: Float, val height: Float, val priority: Double)
    data class Placed(val id: String, val left: Float, val top: Float, val width: Float, val height: Float, val slot: Int)

    private val lastSlot = HashMap<String, Int>()

    fun layout(requests: List<Request>, screenW: Float, screenH: Float, reservedTop: Float = 0f): Map<String, Placed> {
        val placed = LinkedHashMap<String, Placed>()
        val boxes = ArrayList<FloatArray>()
        for (r in requests.sortedBy { it.priority }) {
            val preferred = lastSlot[r.id]
            val order = buildList {
                preferred?.let { add(it) }
                for (s in 0 until maxSlots) if (s != preferred) add(s)
            }
            var chosen: Placed? = null
            for (slot in order) {
                val left = (r.anchorX - r.width / 2).coerceIn(0f, (screenW - r.width).coerceAtLeast(0f))
                val top = r.anchorY - r.height - 14f - slot * (r.height + 2 * margin + 1f)
                if (top < reservedTop || top + r.height > screenH) continue
                val box = floatArrayOf(left - margin, top - margin, left + r.width + margin, top + r.height + margin)
                if (boxes.none { overlaps(it, box) }) {
                    chosen = Placed(r.id, left, top, r.width, r.height, slot)
                    boxes.add(box)
                    break
                }
            }
            if (chosen != null) {
                placed[r.id] = chosen
                lastSlot[r.id] = chosen.slot
            } else {
                lastSlot.remove(r.id)
            }
        }
        lastSlot.keys.retainAll(requests.map { it.id }.toSet())
        return placed
    }

    private fun overlaps(a: FloatArray, b: FloatArray) = a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]
}
