package dev.oatmeal.android

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import dev.oatmeal.android.nudge.Nudges
import androidx.core.content.ContextCompat
import dev.oatmeal.android.ui.AppRoot
import dev.oatmeal.android.ui.MainViewModel

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()

    /** A "Start notes" tap on a meeting notification, waiting for the UI. */
    private val nudge = mutableStateOf<Intent?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) takeNudge(intent)
        setContent {
            // What to do once the mic is granted.
            val afterMic = remember { arrayOfNulls<() -> Unit>(1) }
            val mic = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
                if (result[Manifest.permission.RECORD_AUDIO] == true) afterMic[0]?.invoke()
                afterMic[0] = null
            }
            val calendar = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { vm.calendarAsked() }
            LaunchedEffect(Unit) {
                if (!granted(Manifest.permission.RECORD_AUDIO)) mic.launch(micPermissions())
            }
            val requestMic = { then: () -> Unit ->
                if (granted(Manifest.permission.RECORD_AUDIO)) {
                    then()
                } else {
                    afterMic[0] = then
                    mic.launch(micPermissions())
                }
            }
            val pending = nudge.value
            LaunchedEffect(pending) {
                if (pending == null) return@LaunchedEffect
                nudge.value = null
                val title = pending.getStringExtra(Nudges.EXTRA_TITLE) ?: return@LaunchedEffect
                val people = pending.getStringArrayExtra(Nudges.EXTRA_ATTENDEES)?.toList() ?: emptyList()
                requestMic { vm.startFromNudge(pending.getIntExtra(Nudges.EXTRA_KEY, 0), title, people) }
            }
            AppRoot(
                vm,
                requestMic = requestMic,
                requestCalendar = { calendar.launch(Manifest.permission.READ_CALENDAR) },
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        takeNudge(intent)
    }

    private fun takeNudge(i: Intent?) {
        if (i?.action == Nudges.ACTION_START_NOTE) nudge.value = i
    }

    override fun onStart() {
        super.onStart()
        vm.setVisible(true)
    }

    override fun onStop() {
        vm.setVisible(false)
        super.onStop()
    }

    private fun micPermissions(): Array<String> = buildList {
        add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) add(Manifest.permission.POST_NOTIFICATIONS)
    }.toTypedArray()

    private fun granted(p: String) = ContextCompat.checkSelfPermission(this, p) == PackageManager.PERMISSION_GRANTED
}
