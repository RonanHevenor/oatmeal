# Oatmeal

Personal, local meeting recorder. Phones and Macs record; a server on your tailnet transcribes with Whisper and
writes notes with a local LLM. Notes land in `~/Oatmeal` on the server machine.

See [SPEC.md](SPEC.md) for the API and the design.

| | |
|---|---|
| `server/` | Python server, one package for macOS (MLX), Linux and Windows (CUDA or CPU). Installers in `server/{macos,linux,windows}`. |
| `client/apple/` | iPhone + Mac apps, shared SwiftUI. `cd client/apple && xcodegen && open Oatmeal.xcodeproj` |
| `client/android/` | Android app. `cd client/android && ./gradlew installDebug` |

Clients default to `http://fractal:8765`. Change it in the Mac app's Settings (⌘,), iOS Settings › Oatmeal, or by
long-pressing the status dot on Android.

The server announces itself on the local network over Bonjour as `_oatmeal._tcp` ("Oatmeal on <hostname>",
TXT `version`, `tailnet` = its MagicDNS name), and `GET /health` reports its tailnet name, IP and port, so
clients can find it without typing a URL. Turn the announcement off with `OATMEAL_BONJOUR=0` or
`bonjour = false` in `~/Oatmeal/config.toml`. Bonjour uses `zeroconf` (a server dependency); without it the
server falls back to `dns-sd` on macOS or `avahi-publish-service` on Linux.
