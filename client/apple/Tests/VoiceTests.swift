import XCTest
@testable import Oatmeal

final class VoiceTests: XCTestCase {
    private func tone(_ hz: Double, amp: Float = 0.3, n: Int = 1024, rate: Double = 48_000) -> [Float] {
        (0..<n).map { amp * Float(sin(2 * .pi * hz * Double($0) / rate)) }
    }

    func testPitchOfPureTones() {
        for hz in [110.0, 220.0, 330.0] {
            let x = tone(hz)
            let (level, pitch) = x.withUnsafeBufferPointer { VoiceAnalyzer.analyze($0.baseAddress!, count: x.count, rate: 48_000) }
            XCTAssertGreaterThan(level, 0.5)
            XCTAssertEqual(pitch, hz, accuracy: hz * 0.04, "\(hz) Hz")
        }
    }

    func testSilenceHasNoPitch() {
        let x = [Float](repeating: 0, count: 1024)
        let (level, pitch) = x.withUnsafeBufferPointer { VoiceAnalyzer.analyze($0.baseAddress!, count: x.count, rate: 48_000) }
        XCTAssertLessThan(level, 0.05)
        XCTAssertEqual(pitch, 0)
    }
}
