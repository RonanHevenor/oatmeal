package dev.oatmeal.android.record

import dev.oatmeal.android.data.ServerSettings
import dev.oatmeal.android.logic.Segment
import dev.oatmeal.android.net.OatmealApi
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

/**
 * Sends each rolling segment to `/live/{id}/chunks`, in order, a few tries each. A segment that still fails is
 * dropped: the full upload at the end covers everything.
 */
class LiveChunks(
    private val id: String,
    private val dir: File,
    private val settings: () -> ServerSettings,
    private val retryDelaysMs: List<Long> = listOf(1_000, 3_000, 8_000),
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val queue = Channel<Pair<Segment, File>>(Channel.UNLIMITED)
    private val worker = scope.launch {
        for ((seg, file) in queue) {
            upload(seg, file)
            file.delete()
        }
        dir.delete()
    }

    fun send(segment: Segment, file: File) {
        queue.trySend(segment to file)
    }

    private suspend fun upload(seg: Segment, file: File) {
        for (attempt in 0..retryDelaysMs.size) {
            val s = settings()
            if (OatmealApi.ok(OatmealApi.chunkRequest(s, id, seg.seq, seg.offsetSec, s.language, file))) return
            if (attempt < retryDelaysMs.size) delay(retryDelaysMs[attempt])
        }
    }

    /** No more segments; the queued ones still go out. */
    fun finish() {
        queue.close()
    }
}
