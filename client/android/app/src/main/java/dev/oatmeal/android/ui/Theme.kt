package dev.oatmeal.android.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import dev.oatmeal.android.record.RecorderState
import dev.oatmeal.android.logic.LevelSmoother
import kotlin.math.PI
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.sin

/** SPEC.md › Notes tokens. */
object NotesTheme {
    val surface = Color(0xFFF7F7F2)
    val raised = Color.White
    val soft = Color(0xFFEFEFE8)
    val hairline = Color(0xFF47432A).copy(alpha = 0.2f)
    val ink = Color(0xFF292929)
    val ink2 = Color(0xFF4E4D4B)
    val ink3 = Color(0xFF72726E)
    val ink4 = Color(0xFF818179)
    val accent = Color(0xFFE24FD4)
    val accentFill = accent.copy(alpha = 0.16f)
    val accentInk = Color(0xFF7A2B6E)
    val black = Color(0xFF1C1A18)

    fun statusLabel(status: String): String? = when (status) {
        "queued", "transcribing" -> "Transcribing"
        "summarizing" -> "Writing notes"
        "pending" -> "Waiting to upload"
        "error" -> "Failed"
        else -> null
    }

    fun display(size: Int, line: Int = (size * 1.2f).toInt()) = TextStyle(
        fontFamily = FontFamily.Serif,
        fontWeight = FontWeight.Normal,
        fontSize = size.sp,
        lineHeight = line.sp,
        letterSpacing = (-0.01).em,
        color = ink,
    )

    fun body(
        size: Int,
        color: Color = ink,
        weight: FontWeight = FontWeight.Normal,
        line: TextUnit = TextUnit.Unspecified,
        tracking: TextUnit = 0.em,
    ) = TextStyle(fontSize = size.sp, color = color, fontWeight = weight, lineHeight = line, letterSpacing = tracking)

    val mono = TextStyle(fontFamily = FontFamily.Monospace, fontSize = 12.sp, color = ink4, lineHeight = 22.sp)
}

/** Click without a ripple; dims while pressed. */
fun Modifier.pressable(enabled: Boolean = true, pressedAlpha: Float = 0.6f, onClick: () -> Unit): Modifier = composed {
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    this
        .graphicsLayer { alpha = if (pressed) pressedAlpha else 1f }
        // Touch only: a stray hardware Enter must never "click" whatever ends up focused.
        .onPreviewKeyEvent { it.key == Key.Enter || it.key == Key.NumPadEnter || it.key == Key.DirectionCenter || it.key == Key.Spacebar }
        .clickable(interactionSource = source, indication = null, enabled = enabled, onClick = onClick)
}

/** White raised card with a hairline. */
fun Modifier.card(shape: Shape = RoundedCornerShape(16.dp)): Modifier =
    this.clip(shape).background(NotesTheme.raised, shape).border(0.5.dp, NotesTheme.hairline, shape)

@Composable
fun RoundIcon(icon: ImageVector, label: String, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Box(
        modifier
            .size(36.dp)
            .clip(CircleShape)
            .background(NotesTheme.soft)
            .pressable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = label, tint = NotesTheme.ink, modifier = Modifier.size(18.dp))
    }
}

@Composable
fun Chip(text: String, icon: ImageVector? = null) {
    Row(
        Modifier
            .border(0.5.dp, NotesTheme.hairline, RoundedCornerShape(8.dp))
            .padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        if (icon != null) Icon(icon, null, tint = NotesTheme.ink2, modifier = Modifier.size(13.dp))
        BasicText(text, style = NotesTheme.body(13, NotesTheme.ink2, line = 18.sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Black capsule, the app's primary button. */
@Composable
fun PrimaryButton(text: String, modifier: Modifier = Modifier, icon: ImageVector? = null, height: Dp = 46.dp, onClick: () -> Unit) {
    Row(
        modifier
            .height(height)
            .clip(CircleShape)
            .background(NotesTheme.black)
            .pressable(pressedAlpha = 0.75f, onClick = onClick)
            .padding(horizontal = 20.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
    ) {
        if (icon != null) Icon(icon, null, tint = Color.White, modifier = Modifier.size(18.dp))
        BasicText(text, style = NotesTheme.body(15, Color.White, FontWeight.SemiBold))
    }
}

/** Seconds since this composable started, read in draw so only the canvas redraws. */
@Composable
fun rememberFrameTime(): () -> Double {
    var t by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(Unit) {
        val start = withFrameNanos { it }
        while (true) withFrameNanos { t = (it - start) / 1e9f }
    }
    return { t.toDouble() }
}

@Composable
fun PulsingDot(color: Color = NotesTheme.accent, size: Dp = 7.dp) {
    val time = rememberFrameTime()
    Canvas(Modifier.size(size)) {
        val a = 0.35f + 0.65f * sin(time() * PI / 1.2).pow(2).toFloat()
        drawCircle(color.copy(alpha = a))
    }
}

/** A small accent arc that spins while the Mac works. */
@Composable
fun Spinner(modifier: Modifier = Modifier, color: Color = NotesTheme.accent, size: Dp = 16.dp) {
    val turn by rememberInfiniteTransition(label = "spin").animateFloat(
        0f,
        360f,
        infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Restart),
        label = "turn",
    )
    Canvas(modifier.size(size)) {
        val w = 2.dp.toPx()
        drawCircle(color.copy(alpha = 0.18f), radius = (this.size.minDimension - w) / 2, style = Stroke(w))
        drawArc(color, turn, 100f, false, Offset(w / 2, w / 2), Size(this.size.width - w, this.size.height - w), style = Stroke(w, cap = StrokeCap.Round))
    }
}

/** Five bars that dance with the live mic level. */
@Composable
fun LevelBars(modifier: Modifier = Modifier, tint: Color = NotesTheme.accent, paused: Boolean = false) {
    val time = rememberFrameTime()
    val smoother = remember { LevelSmoother(0.05f, 0.25f) }
    val last = remember { floatArrayOf(0f) }
    Canvas(modifier) {
        val t = time()
        val dt = (t - last[0]).toFloat().coerceIn(0f, 0.1f)
        last[0] = t.toFloat()
        val level = smoother.update(if (paused) 0f else RecorderState.level.value, dt).toDouble()
        val w = size.width / 8.2f
        val shape = doubleArrayOf(0.55, 0.85, 1.0, 0.75, 0.5)
        for (i in 0 until 5) {
            val wobble = 0.55 + 0.45 * sin(t * (9 + i * 2.3) + i * 1.7)
            val idle = 0.4 + 0.08 * sin(t * 2.2 + i * 0.9)
            val h = max(w * 2.4, size.height * (idle + (1 - idle) * level * wobble * shape[i])).toFloat()
            drawRoundRect(
                tint.copy(alpha = if (paused) 0.35f else 1f),
                Offset(i * 1.8f * w, (size.height - h) / 2f),
                Size(w, h),
                CornerRadius(w / 2f),
            )
        }
    }
}

@Composable
fun SectionLabel(text: String, modifier: Modifier = Modifier) {
    BasicText(text, style = NotesTheme.body(13, NotesTheme.ink3, FontWeight.Medium), modifier = modifier.padding(top = 24.dp, bottom = 8.dp))
}
