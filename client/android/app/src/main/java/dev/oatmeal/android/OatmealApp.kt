package dev.oatmeal.android

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.net.ConnectivityManager
import android.net.Network
import dev.oatmeal.android.calendar.CalendarRepository
import dev.oatmeal.android.data.PendingStore
import dev.oatmeal.android.data.SettingsStore
import dev.oatmeal.android.notes.LibraryRepository
import dev.oatmeal.android.notes.NotesRepository
import dev.oatmeal.android.upload.Uploads
import java.io.File

class OatmealApp : Application() {
    lateinit var store: PendingStore
        private set
    lateinit var settings: SettingsStore
        private set
    lateinit var notes: NotesRepository
        private set
    lateinit var calendar: CalendarRepository
        private set
    lateinit var library: LibraryRepository
        private set

    override fun onCreate() {
        super.onCreate()
        instance = this
        store = PendingStore(recordingsDir())
        settings = SettingsStore(this)
        notes = NotesRepository(File(filesDir, "notes")) { settings.current() }
        calendar = CalendarRepository(this)
        library = LibraryRepository { settings.current() }
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL_RECORDING, getString(R.string.channel_recording), NotificationManager.IMPORTANCE_LOW).apply {
                setShowBadge(false)
            },
        )
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL_MEETINGS, getString(R.string.channel_meetings), NotificationManager.IMPORTANCE_HIGH),
        )
        store.prune(System.currentTimeMillis())
        Uploads.kick(this)
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(
            object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) = Uploads.kick(this@OatmealApp)
            },
        )
    }

    fun recordingsDir(): File = File(filesDir, "recordings").apply { mkdirs() }

    companion object {
        const val CHANNEL_RECORDING = "recording"
        const val CHANNEL_MEETINGS = "meetings"
        lateinit var instance: OatmealApp
            private set
    }
}
