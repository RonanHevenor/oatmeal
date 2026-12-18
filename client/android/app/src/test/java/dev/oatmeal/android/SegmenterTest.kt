package dev.oatmeal.android

import dev.oatmeal.android.logic.Segment
import dev.oatmeal.android.logic.Segmenter
import dev.oatmeal.android.logic.samplesToUs
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SegmenterTest {
    private val frame = 1024L // AAC samples per frame
    private val rate = 48_000

    /** Frame timestamps for [seconds] of recording, counted in captured samples. */
    private fun frames(fromSamples: Long, seconds: Double): Pair<List<Long>, Long> {
        val out = ArrayList<Long>()
        var s = fromSamples
        val end = fromSamples + (seconds * rate).toLong()
        while (s < end) {
            out += samplesToUs(s, rate)
            s += frame
        }
        return out to s
    }

    @Test fun cutsEveryTenSecondsOnFrameBoundaries() {
        val seg = Segmenter()
        val (pts, _) = frames(0, 25.0)
        val opened = pts.mapNotNull { seg.onFrame(it) }
        assertEquals(listOf(0, 1, 2), opened.map { it.seq })
        assertEquals(0.0, opened[0].offsetSec, 0.0)
        assertEquals(10.0, opened[1].offsetSec, 0.03)
        assertEquals(20.0, opened[2].offsetSec, 0.05)
        assertEquals(opened[2], seg.current)
    }

    @Test fun pausesDoNotCount() {
        // 6 s, a pause of any length (no samples captured), then 8 s more.
        val seg = Segmenter()
        val (a, afterA) = frames(0, 6.0)
        val (b, _) = frames(afterA, 8.0)
        val opened = (a + b).mapNotNull { seg.onFrame(it) }
        assertEquals(2, opened.size)
        // The second segment starts 10 s into recorded time, not wall time.
        assertEquals(10.0, opened[1].offsetSec, 0.03)
    }

    @Test fun keepsWritingInsideASegment() {
        val seg = Segmenter(segmentUs = 1_000_000)
        assertEquals(Segment(0, 0), seg.onFrame(0))
        assertNull(seg.onFrame(999_999))
        assertEquals(Segment(1, 1_000_000), seg.onFrame(1_000_000))
    }

    @Test fun samplesToMicros() {
        assertEquals(1_000_000L, samplesToUs(48_000, 48_000))
        assertEquals(21_333L, samplesToUs(1024, 48_000))
    }
}
