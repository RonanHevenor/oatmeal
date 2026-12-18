package dev.oatmeal.android.logic

/** `MM:SS`, or `H:MM:SS` from an hour on. */
fun formatElapsed(totalSeconds: Long): String {
    val s = totalSeconds.coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    return if (h > 0) {
        "%d:%02d:%02d".format(h, m, sec)
    } else {
        "%02d:%02d".format(m, sec)
    }
}

/** `just now`, `12 s ago`, `3 min ago`, `2 hr ago`. */
fun relativeTime(thenMillis: Long, nowMillis: Long): String {
    val s = ((nowMillis - thenMillis) / 1000).coerceAtLeast(0)
    return when {
        s < 5 -> "just now"
        s < 60 -> "$s s ago"
        s < 3600 -> "${s / 60} min ago"
        else -> "${s / 3600} hr ago"
    }
}
