package dev.oatmeal.android.upload

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dev.oatmeal.android.OatmealApp
import dev.oatmeal.android.data.PendingRecording
import dev.oatmeal.android.data.PendingStore
import dev.oatmeal.android.data.ServerSettings
import dev.oatmeal.android.net.OatmealApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

object Uploads {
    private const val WORK_NAME = "upload"

    /** Queue an upload pass if anything is pending. Network changes and backoff are handled by WorkManager. */
    fun kick(context: Context) {
        val app = context.applicationContext as OatmealApp
        if (app.store.pending().isEmpty() || UploadWorker.running.get()) return
        val request = OneTimeWorkRequestBuilder<UploadWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(WORK_NAME, ExistingWorkPolicy.REPLACE, request)
    }
}

class UploadWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val app = applicationContext as OatmealApp
        val store = app.store
        val settings = app.settings.current()
        var failed = false
        val tried = HashSet<String>()
        running.set(true)
        try {
            while (true) {
                val rec = store.pending().firstOrNull { it.id !in tried } ?: break
                tried += rec.id
                upload(store, settings, rec)?.let { ok -> if (!ok) failed = true }
            }
        } finally {
            running.set(false)
        }
        store.prune(System.currentTimeMillis())
        if (failed) Result.retry() else Result.success()
    }

    /** null when the recording was dropped because its audio is gone. */
    private fun upload(store: PendingStore, settings: ServerSettings, rec: PendingRecording): Boolean? {
        val file = store.fileFor(rec)
        if (!file.exists()) {
            store.remove(rec.id)
            return null
        }
        val ok = OatmealApi.upload(settings, rec, file)
        if (ok) store.markUploaded(rec.id, System.currentTimeMillis())
        return ok
    }

    companion object {
        val running = AtomicBoolean(false)
    }
}
