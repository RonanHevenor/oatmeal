import ActivityKit
import AppIntents
import SwiftUI
import WidgetKit

@main
struct OatmealWidgets: WidgetBundle {
    var body: some Widget { RecordingLiveActivity() }
}

private let orchid = Color(red: 0xE2 / 255, green: 0x4F / 255, blue: 0xD4 / 255)
private let ink = Color(red: 0x29 / 255, green: 0x29 / 255, blue: 0x29 / 255)
private let paper = Color(red: 0xF7 / 255, green: 0xF7 / 255, blue: 0xF2 / 255)

/// The app's mark: a ring, with a dot while recording.
struct Ring: View {
    var color: Color = orchid
    var size: CGFloat = 22
    var paused = false
    var body: some View {
        ZStack {
            Circle().strokeBorder(color, lineWidth: size * 0.16)
            if !paused { Circle().fill(color).frame(width: size * 0.32, height: size * 0.32) }
        }
        .frame(width: size, height: size)
    }
}

struct ElapsedText: View {
    let state: RecordingAttributes.ContentState
    var body: some View {
        if state.paused {
            Text(Self.format(state.elapsedAtPause))
        } else {
            Text(timerInterval: state.timerStart...Date.distantFuture, countsDown: false)
        }
    }
    static func format(_ s: Double) -> String {
        let t = Int(s); let h = t / 3600, m = (t % 3600) / 60, sec = t % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, sec) : String(format: "%d:%02d", m, sec)
    }
}

struct RecordingLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: RecordingAttributes.self) { context in
            // Lock Screen / banner: white on orchid
            HStack(spacing: 14) {
                Ring(color: .white, size: 30, paused: context.state.paused)
                VStack(alignment: .leading, spacing: 2) {
                    Text(context.state.paused ? "Paused" : "Serving Oatmeal")
                        .font(.system(size: 13, weight: .semibold)).foregroundStyle(.white.opacity(0.85))
                    Text(context.state.title).font(.system(size: 16, weight: .semibold)).foregroundStyle(.white).lineLimit(1)
                    ElapsedText(state: context.state)
                        .font(.system(size: 14, weight: .medium)).monospacedDigit().foregroundStyle(.white.opacity(0.8))
                }
                Spacer(minLength: 8)
                Button(intent: TogglePauseRecordingIntent()) {
                    Image(systemName: context.state.paused ? "play.fill" : "pause.fill")
                        .font(.system(size: 15, weight: .bold)).foregroundStyle(.white)
                        .frame(width: 44, height: 44).background(Circle().fill(Color.white.opacity(0.22)))
                }
                .buttonStyle(.plain)
                Button(intent: EndRecordingIntent()) {
                    Text("End").font(.system(size: 15, weight: .bold)).foregroundStyle(orchid)
                        .frame(width: 60, height: 44).background(Capsule().fill(Color.white))
                }
                .buttonStyle(.plain)
            }
            .padding(16)
            .activityBackgroundTint(orchid)
            .activitySystemActionForegroundColor(.white)
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Ring(size: 28, paused: context.state.paused).padding(.leading, 4)
                }
                DynamicIslandExpandedRegion(.center) {
                    VStack(spacing: 2) {
                        Text(context.state.paused ? "Paused" : "Serving Oatmeal")
                            .font(.system(size: 12, weight: .semibold)).foregroundStyle(orchid)
                        Text(context.state.title).font(.system(size: 15, weight: .semibold)).lineLimit(1)
                    }
                }
                DynamicIslandExpandedRegion(.trailing) {
                    ElapsedText(state: context.state).font(.system(size: 15, weight: .semibold)).monospacedDigit()
                        .frame(maxWidth: 64, alignment: .trailing)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    HStack(spacing: 10) {
                        Button(intent: TogglePauseRecordingIntent()) {
                            Label(context.state.paused ? "Resume" : "Pause", systemImage: context.state.paused ? "play.fill" : "pause.fill")
                                .font(.system(size: 14, weight: .semibold)).frame(maxWidth: .infinity).frame(height: 40)
                                .background(Capsule().fill(Color.white.opacity(0.16)))
                        }
                        .buttonStyle(.plain)
                        Button(intent: EndRecordingIntent()) {
                            Text("End").font(.system(size: 14, weight: .bold)).foregroundStyle(orchid)
                                .frame(maxWidth: .infinity).frame(height: 40).background(Capsule().fill(Color.white))
                        }
                        .buttonStyle(.plain)
                    }
                    .padding(.top, 6)
                }
            } compactLeading: {
                Ring(size: 16, paused: context.state.paused)
            } compactTrailing: {
                ElapsedText(state: context.state).font(.system(size: 14, weight: .semibold)).monospacedDigit()
                    .foregroundStyle(orchid).frame(maxWidth: 48)
            } minimal: {
                Ring(size: 16, paused: context.state.paused)
            }
            .keylineTint(orchid)
        }
    }
}
