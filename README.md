# Joyeer Remote Desktop

Native, low-latency macOS Remote Desktop (RDP) server built in pure
[Joyeer](https://github.com/joyeer-lang/joyeer) for Windows built-in
**Remote Desktop Connection (`mstsc.exe`)**
([design plan 0019](https://github.com/joyeer-lang/joyeer/blob/main/docs/plan/0019-windows-macos-remote-desktop.md)).

## Module layout

| Directory | Module | Role |
|---|---|---|
| `hal/` | `remote_desktop.host.hal` | Pure-Joyeer macOS bindings for the AppKit menu bar, ScreenCaptureKit, VideoToolbox, virtual displays, input, cursor and clipboard |
| `rdp/tls/` | `remote_desktop.rdp.tls` | Pure-Joyeer non-blocking IPv4 TCP + OpenSSL 3 STARTTLS (`TLS 1.2/1.3`) and self-signed RSA-2048 X.509 v3 certificate generation |
| `rdp/protocol/` | `remote_desktop.rdp.wire` | Pure-Joyeer `[MS-RDPBCGR]` + `[MS-RDPEDYC]` + `[MS-RDPEGFX]` AVC420 (ZGFX `0x04`) + `[MS-RDPEUDP]` over `System.udp*` + XT scancode keymap, clipboard echo suppression, and resize debouncing |
| `rdp/session/` | `remote_desktop.rdp.session` | Live macOS RDP session wiring TLS, `[MS-RDPEGFX]` AVC420 VideoToolbox H.264 streaming, `CAPSTYPE_LARGE_POINTER` HiDPI hardware cursors, and `CGEventPost` input |
| `rdp/server/` | `remote_desktop.rdp.server` | macOS RDP server CLI and menu bar app entry point |
| `tests/rdp_wire/` | `remote_desktop.rdp.wire.tests` | Portable pure-Joyeer unit tests (TPKT/X.224, MCS, EGFX/ZGFX, scancode/ergonomics, and `[MS-RDPEUDP]` loopback over `System.udp*`) |
| `tests/rdp_e2e/` | `remote_desktop.rdp.e2e` | macOS ARM64 E2E test (real TCP + OpenSSL 3 TLS + `[MS-RDPBCGR]` + `[MS-RDPEGFX]` AVC420 hardware H.264 encode/decode + dynamic resize + Fast-Path input) |

## Prerequisites

- [Joyeer](https://github.com/joyeer-lang/joyeer) toolchain (`joyeer` and `fern`, either on `PATH`, passed via `-DJOYEER_FERN=...`, or built in a sibling `../joyeer-lang` checkout)
- CMake, Ninja, and Homebrew OpenSSL 3 (`brew install openssl@3`) on macOS

## macOS menu bar app

With the Release toolchain and OpenSSL 3 static archives available, run from
the repository root:

```bash
cmake -S . -B out/build -G Ninja \
  -DJOYEER_FERN=/path/to/fern
cmake --build out/build --target JoyeerRemoteDesktopApp
open "out/build/Joyeer Remote Desktop.app"
```

On launch (without a Dock icon or main window), the app checks **Screen
Recording** and **Accessibility** permissions and starts the server
automatically once both are granted. If either permission is missing, it stays
stopped (`Permissions required`) and prompts you to grant **Screen Recording**
(to share the display) and/or **Accessibility** (to allow remote keyboard and
mouse input). Approve each in macOS, then return to the display icon in the
menu bar → **System Permissions** or **Start Server** (or reopen the app if
macOS asks). Choose **Later** to defer setup. Retrying a permission opens its
pane in System Settings → Privacy & Security.

The menu shows the listener or connected client and remembers your choices for
access, port, frame rate, bit rate, Ctrl key mapping, cursor, and virtual
display settings. Stop the server before changing settings. **Stop Server** and
**Quit Remote Desktop** both disconnect the client and release the listener.

**This Mac Only** (the default) binds to `127.0.0.1`. To connect from Windows,
choose **All Interfaces** and confirm when starting.
Connect to `<mac-ip>:<port>` in `mstsc.exe`. The standalone CLI also accepts
`--menu-bar` as its first argument to run the same menu without packaging.

> **Warning:** TLS encrypts traffic but this server does not authenticate
> clients yet. Anyone who can reach the port can view and control the Mac. Only
> expose the server on an isolated, trusted network, never to the internet.

## Build and distribute with Xcode

Open [JoyeerRemoteDesktop.xcodeproj](JoyeerRemoteDesktop.xcodeproj), select
**JoyeerRemoteDesktop → My Mac**, and use **Product → Run** for a locally
signed Debug build. The target is for Apple Silicon and macOS 27.2 or later.
Xcode runs the same CMake and Fern build as the command line for the executable,
then assembles and signs the app itself. The prerequisites above still apply.

For distribution outside the Mac App Store:

1. Sign in under **Xcode → Settings → Apple Accounts**. Install a **Developer ID
   Application** certificate with its matching private key in your login keychain.
2. Create `Local.xcconfig` next to the project and add `DEVELOPMENT_TEAM = YOUR_TEAM_ID`.
   If Xcode cannot find Fern, also add `JOYEER_FERN = /absolute/path/to/fern`.
   This file is ignored by Git. Keep passwords and private keys out of it.
3. Choose **Product → Archive**. The shared scheme builds Release with Hardened
   Runtime, a Developer ID signature, and a secure timestamp.
4. In **Window → Organizer → Archives**, choose **Distribute App → Direct
   Distribution** and follow the prompts to submit to Apple for notarization.
   After acceptance, export the notarized app from Organizer. This flow uses
   Xcode's Apple account, not a `notarytool` keychain profile.

An archive alone is not notarized. For GitHub Releases, package the **exported**
app, not the `.xcarchive` or the ad-hoc signed CMake build. For example, from
the export directory:

```bash
xcrun stapler validate "Joyeer Remote Desktop.app"
ditto -c -k --keepParent "Joyeer Remote Desktop.app" Joyeer-Remote-Desktop-arm64.zip
shasum -a 256 Joyeer-Remote-Desktop-arm64.zip > SHA256SUMS.txt
```

### Build a signed DMG

After steps 1 and 2 above, select **PackageDMG → My Mac** and choose
**Product → Build** (`Cmd+B`), or run from the repository root:

```bash
xcodebuild -project JoyeerRemoteDesktop.xcodeproj -scheme PackageDMG build
```

The scheme builds a fresh Release app, packages it with an Applications
shortcut, and signs the disk image with the same Developer ID certificate.
It writes `Joyeer-Remote-Desktop-<version>-<architecture>.dmg` and
`SHA256SUMS.txt` to `out/release/`. Rebuilding replaces the same version's
image and the checksum file.

This is a local build, not an upload. For public distribution, submit the
**DMG** to [Apple for notarization](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow),
staple the accepted ticket to the DMG, then regenerate its SHA-256 checksum
because stapling changes the file. The scheme does not reuse an app exported
from Organizer.

## Command line: Connect from Windows `mstsc.exe` to macOS

1. Bundle the static OpenSSL 3 archive and build the Release RDP server binary:

```bash
cmake -S . -B out/build -G Ninja
cmake --build out/build
fern build --release --manifest-path rdp/server/project.toml
```

2. Run the macOS RDP server (grant **Screen Recording** and **Accessibility**
   permissions to your terminal in macOS System Settings → Privacy & Security):

```bash
rdp/server/target/release/remote_desktop-rdp-server/build-1/remote-desktop-rdp-server \
  --bind 0.0.0.0 --port 3389 --fps 60 --bitrate 16000000 --keymap productivity
```

3. On Windows, open **Remote Desktop Connection (`mstsc.exe`)**, enter
   `<mac-ip>:3389`, accept the self-signed TLS certificate prompt, and connect
   directly to your Mac.

## Running tests

Portable pure-Joyeer RDP + `[MS-RDPEUDP]` wire tests (macOS, Windows, Linux):

```bash
fern test --workspace workspace.toml
```

macOS ARM64 hardware VideoToolbox + TLS + RDP EGFX AVC420 E2E tests:

```bash
fern test --manifest-path tests/rdp_e2e/project.toml
```
