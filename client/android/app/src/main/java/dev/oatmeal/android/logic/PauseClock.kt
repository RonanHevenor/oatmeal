package dev.oatmeal.android.logic

/**
 * Recorded time, not counting pauses. All times are on one monotonic clock (elapsedRealtime) in milliseconds.
 * Immutable so it can sit in a StateFlow.
 */
data class PauseClock(val startedAt: Long, val pausedTotal: Long = 0, val pausedAt: Long? = null) {
    val isPaused: Boolean get() = pausedAt != null

    fun elapsedMillis(now: Long): Long {
        val pausedNow = pausedAt?.let { now - it } ?: 0
        return (now - startedAt - pausedTotal - pausedNow).coerceAtLeast(0)
    }

    fun pause(now: Long): PauseClock = if (pausedAt != null) this else copy(pausedAt = now)

    fun resume(now: Long): PauseClock = if (pausedAt == null) this else copy(pausedTotal = pausedTotal + (now - pausedAt), pausedAt = null)
}
