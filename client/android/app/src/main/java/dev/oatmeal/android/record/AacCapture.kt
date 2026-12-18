package dev.oatmeal.android.record

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.media.MediaRecorder
import android.util.Log
import dev.oatmeal.android.logic.Segment
import dev.oatmeal.android.logic.Segmenter
import dev.oatmeal.android.logic.amplitudeToLevel
import dev.oatmeal.android.logic.samplesToUs
import java.io.File
import kotlin.math.abs

/**
 * Captures the mic once and encodes it once to AAC, writing every frame both to the whole recording ([full])
 * and to rolling segments in [segmentDir] for live transcription. Time is counted in captured samples, so
 * pauses don't count.
 */
class AacCapture(
    private val full: File,
    private val segmentDir: File,
    private val onSegment: (Segment, File) -> Unit,
    private val onLevel: (Float) -> Unit,
    segmentUs: Long = 10_000_000L,
) {
    private val segmenter = Segmenter(segmentUs)
    @Volatile private var running = false
    @Volatile var paused = false
    private var thread: Thread? = null
    private var record: AudioRecord? = null
    private var codec: MediaCodec? = null
    private var fullMuxer: MediaMuxer? = null
    private var fullTrack = -1
    private var segMuxer: MediaMuxer? = null
    private var segTrack = -1
    private var segFile: File? = null
    private var format: MediaFormat? = null
    private var samples = 0L
    var framesWritten = 0
        private set

    /** Returns false if the mic or encoder couldn't be opened. */
    @SuppressLint("MissingPermission")
    fun start(): Boolean {
        val min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        return try {
            val r = AudioRecord(MediaRecorder.AudioSource.MIC, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(min, CHUNK * 4))
            if (r.state != AudioRecord.STATE_INITIALIZED) {
                r.release()
                return false
            }
            val fmt = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, RATE, 1).apply {
                setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                setInteger(MediaFormat.KEY_BIT_RATE, 96_000)
                setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, CHUNK * 2)
            }
            val c = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
            c.configure(fmt, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            c.start()
            segmentDir.mkdirs()
            fullMuxer = MediaMuxer(full.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            r.startRecording()
            record = r
            codec = c
            running = true
            thread = Thread(::loop, "oatmeal-capture").apply { start() }
            true
        } catch (e: Exception) {
            Log.w(TAG, "could not start capture", e)
            release()
            false
        }
    }

    /** Ends the capture and finishes the files. True if the whole recording has audio. */
    fun stop(): Boolean {
        running = false
        thread?.join(5_000)
        thread = null
        return framesWritten > 0
    }

    private fun loop() {
        val pcm = ByteArray(CHUNK * 2)
        val info = MediaCodec.BufferInfo()
        var recordPaused = false
        val c = codec ?: return
        val r = record ?: return
        try {
            while (running) {
                if (paused != recordPaused) {
                    recordPaused = paused
                    if (recordPaused) r.stop() else r.startRecording()
                    onLevel(0f)
                }
                if (recordPaused) {
                    drain(c, info, false)
                    Thread.sleep(20)
                    continue
                }
                val n = r.read(pcm, 0, pcm.size)
                if (n <= 0) continue
                onLevel(amplitudeToLevel(peak(pcm, n)))
                var off = 0
                while (off < n) {
                    val idx = c.dequeueInputBuffer(10_000)
                    if (idx < 0) {
                        drain(c, info, false)
                        continue
                    }
                    val buf = c.getInputBuffer(idx) ?: continue
                    buf.clear()
                    val len = minOf(buf.remaining(), n - off)
                    buf.put(pcm, off, len)
                    c.queueInputBuffer(idx, 0, len, samplesToUs(samples, RATE), 0)
                    samples += len / 2
                    off += len
                    drain(c, info, false)
                }
            }
            // End of stream: flush the encoder.
            val idx = c.dequeueInputBuffer(50_000)
            if (idx >= 0) c.queueInputBuffer(idx, 0, 0, samplesToUs(samples, RATE), MediaCodec.BUFFER_FLAG_END_OF_STREAM)
            drain(c, info, true)
        } catch (e: Exception) {
            Log.w(TAG, "capture stopped", e)
        } finally {
            closeSegment()
            try {
                if (fullTrack >= 0) fullMuxer?.stop()
            } catch (e: Exception) {
                Log.w(TAG, "could not finish recording", e)
            }
            release()
            onLevel(0f)
        }
    }

    private fun drain(c: MediaCodec, info: MediaCodec.BufferInfo, untilEnd: Boolean) {
        val deadline = System.nanoTime() + 2_000_000_000L
        while (true) {
            val idx = c.dequeueOutputBuffer(info, if (untilEnd) 10_000 else 0)
            when {
                idx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                    format = c.outputFormat
                    fullMuxer?.let { m ->
                        fullTrack = m.addTrack(c.outputFormat)
                        m.start()
                    }
                }
                idx >= 0 -> {
                    val buf = c.getOutputBuffer(idx)
                    val config = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
                    if (buf != null && info.size > 0 && !config && fullTrack >= 0) write(buf, info)
                    c.releaseOutputBuffer(idx, false)
                    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return
                }
                else -> if (!untilEnd || System.nanoTime() > deadline) return
            }
        }
    }

    private fun write(buf: java.nio.ByteBuffer, info: MediaCodec.BufferInfo) {
        fullMuxer?.writeSampleData(fullTrack, buf.duplicate(), info)
        framesWritten++
        segmenter.onFrame(info.presentationTimeUs)?.let { openSegment(it) }
        val seg = segmenter.current ?: return
        val m = segMuxer ?: return
        val shifted = MediaCodec.BufferInfo().apply { set(info.offset, info.size, info.presentationTimeUs - seg.startUs, info.flags) }
        m.writeSampleData(segTrack, buf.duplicate(), shifted)
    }

    private var openSeg: Segment? = null

    private fun openSegment(s: Segment) {
        closeSegment()
        val f = File(segmentDir, "seg-${s.seq}.m4a")
        try {
            val m = MediaMuxer(f.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            segTrack = m.addTrack(format ?: return)
            m.start()
            segMuxer = m
            segFile = f
            openSeg = s
        } catch (e: Exception) {
            Log.w(TAG, "could not open segment", e)
            segMuxer = null
        }
    }

    private fun closeSegment() {
        val m = segMuxer ?: return
        val f = segFile
        val s = openSeg
        segMuxer = null
        try {
            m.stop()
            m.release()
            if (f != null && s != null) onSegment(s, f)
        } catch (e: Exception) {
            Log.w(TAG, "could not finish segment", e)
            runCatching { m.release() }
            f?.delete()
        }
    }

    private fun release() {
        runCatching { record?.stop() }
        runCatching { record?.release() }
        record = null
        runCatching { codec?.stop() }
        runCatching { codec?.release() }
        codec = null
        runCatching { fullMuxer?.release() }
        fullMuxer = null
    }

    private fun peak(pcm: ByteArray, n: Int): Int {
        var p = 0
        var i = 0
        while (i + 1 < n) {
            val v = abs(((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xFF)).toShort().toInt())
            if (v > p) p = v
            i += 2
        }
        return p
    }

    companion object {
        const val RATE = 48_000
        private const val CHUNK = 2048 // samples per read
        private const val TAG = "Oatmeal"
    }
}
