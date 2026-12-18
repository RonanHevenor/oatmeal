package dev.oatmeal.android.logic

/** A rolling segment: its number from 0 and where it starts in recorded time (pauses excluded). */
data class Segment(val seq: Int, val startUs: Long) {
    val offsetSec: Double get() = startUs / 1_000_000.0
}

/** Recorded time from the number of samples captured, so paused time never counts. */
fun samplesToUs(samples: Long, rate: Int): Long = samples * 1_000_000L / rate

/** Splits encoded frames into segments of about [segmentUs] each, cutting only on frame boundaries. */
class Segmenter(private val segmentUs: Long = 10_000_000L) {
    var current: Segment? = null
        private set

    /** The segment to open before writing a frame stamped [ptsUs], or null to keep writing to the current one. */
    fun onFrame(ptsUs: Long): Segment? {
        val c = current
        if (c != null && ptsUs - c.startUs < segmentUs) return null
        val next = Segment((c?.seq ?: -1) + 1, ptsUs)
        current = next
        return next
    }
}
