import SwiftUI

struct RGB: Equatable {
    var r: Double, g: Double, b: Double

    init(hex: UInt32) {
        r = Double((hex >> 16) & 0xFF) / 255
        g = Double((hex >> 8) & 0xFF) / 255
        b = Double(hex & 0xFF) / 255
    }

    init(r: Double, g: Double, b: Double) { self.r = r; self.g = g; self.b = b }

    func mix(_ o: RGB, _ t: Double) -> RGB {
        RGB(r: r + (o.r - r) * t, g: g + (o.g - g) * t, b: b + (o.b - b) * t)
    }

    var color: Color { Color(red: r, green: g, blue: b) }
}

@inline(__always) func clamp01(_ x: Double) -> Double { min(max(x, 0), 1) }

func easeInOut(_ x: Double) -> Double {
    let x = clamp01(x)
    return x < 0.5 ? 4 * x * x * x : 1 - pow(-2 * x + 2, 3) / 2
}

/// "MM:SS", or "H:MM:SS" past an hour.
func formatElapsed(_ seconds: TimeInterval) -> String {
    let s = max(0, Int(seconds))
    let h = s / 3600, m = (s % 3600) / 60, sec = s % 60
    return h > 0 ? String(format: "%d:%02d:%02d", h, m, sec) : String(format: "%02d:%02d", m, sec)
}

/// Maps an AVAudioRecorder dB reading (-160…0) to 0…1 with a perceptual curve.
func normalizedLevel(db: Float) -> Float {
    let x = min(max((db + 55) / 55, 0), 1)
    return pow(x, 1.6)
}
