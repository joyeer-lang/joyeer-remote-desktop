# AGENTS.md - Joyeer Remote Desktop

> Native, low-latency macOS Remote Desktop (RDP) server for Windows Remote
> Desktop Connection (`mstsc.exe`), built in 100% pure Joyeer.

Value semantics, deterministic destruction, and zero C/Objective-C/Swift source
files are core constraints of this repository. Read [README.md](README.md) first
for module layout and usage.

## Essential commands

Build out of source; never run `cmake .` at the repository root.

Bundle the static OpenSSL 3 archive (`rdp/tls/native/libJoyeerRemoteDesktopTls.a`)
and build the signed macOS menu bar app:

```bash
cmake -S . -B out/build -G Ninja -DJOYEER_FERN=/path/to/fern
cmake --build out/build --target JoyeerRemoteDesktopApp
codesign --verify --deep --strict "out/build/Joyeer Remote Desktop.app"
```

Run tests (portable wire suite and macOS ARM64 hardware VideoToolbox + TLS E2E):

```bash
fern test --workspace workspace.toml
fern test --manifest-path tests/rdp_e2e/project.toml
```

Use `--release` for Release validation. Keep toolchain provisioning separate
from configure, build, and test.

## Architectural constraints

- **100% pure Joyeer:** keep zero `.c`, `.m`, `.mm`, or `.swift` source files.
  Bind macOS frameworks (`AppKit`, `ApplicationServices`, `CoreFoundation`,
  `CoreGraphics`, `CoreMedia`, `CoreVideo`, `Foundation`, `IOSurface`,
  `ScreenCaptureKit`, `VideoToolbox`) and static OpenSSL 3 directly through
  Joyeer C interop (`@c_extern`, `@c_data`, `@c_struct()`, `@c_callback()`,
  `@c_indirect()`, `[native.macos].frameworks`, and `native-libraries`).
- **Keep module boundaries clean:**
  - `rdp/protocol/` (`remote_desktop.rdp.wire`): pure, portable wire codecs
    (`[MS-RDPBCGR]`, `[MS-RDPEDYC]`, `[MS-RDPEGFX]` AVC420 / ZGFX `0x04`,
    `[MS-RDPEUDP]`, scancode/ergonomics). Never add macOS-only or native
    bindings here.
  - `rdp/tls/` (`remote_desktop.rdp.tls`): non-blocking IPv4 TCP + OpenSSL 3
    STARTTLS and self-signed RSA-2048 X.509 v3 certificate generation.
  - `hal/` (`remote_desktop.host.hal`): macOS capture, hardware H.264/HEVC
    encode/decode, virtual displays, input/cursor/clipboard, and the AppKit
    menu bar host (`menu_macos.joyeer`).
  - `rdp/session/` (`remote_desktop.rdp.session`): live session orchestration
    connecting TLS, wire codecs, and the macOS HAL.
  - `rdp/server/` (`remote_desktop.rdp.server`): CLI and menu bar `.app` entry
    point (`main.joyeer`, `Info.plist`, `AppIcon.icns`).
- **Menu bar safety defaults:** the menu bar app defaults to `127.0.0.1`
  (`This Mac Only`), checks Screen Recording and Accessibility permissions on
  launch (prompting for missing permissions instead of starting, or
  auto-starting once granted), runs the server in an isolated `--menu-worker`
  child process with a status pipe and parent-exit watchdog, and requires
  explicit confirmation before binding `0.0.0.0`.
- **Foreign callback lifecycle:** any `@c_callback()` invoked from a foreign OS
  thread must follow the Joyeer runtime acquire / synchronous drain / release
  protocol before teardown.

## Coding rules

- In Joyeer, prefer `let`, use `var` for mutation, and use `struct` for
  aggregates. Put explicit types on public signatures. Use `Optional` for
  absence and `Result` for recoverable failure; use named calls such as
  `print(value: text)`.
- Joyeer `main(args: [String])` excludes the executable name. Parse CLI flags
  starting at `args[0]`, including arguments passed via `NSTask` or `fern`.
- Write all documentation in English. Follow [.gitattributes](.gitattributes):
  text files use LF on every platform, and binary assets (`.icns`, `.png`, `.a`)
  stay binary.
- Write any reusable packaging or release scripts in cross-platform Python 3.9+
  with the standard library. Use `subprocess.run` with argument arrays, never
  `shell=True` or shell command strings.
- Do not commit build outputs (`out/`, `target/`, `rdp/tls/native/*.a`).

## Verification workflow

- **Documentation only:** check wording, links, examples, and consistency.
  Builds and runtime tests are unnecessary unless executable behavior changes.
- **Bug fixes:** add or find a failing test first, run it, and observe the
  expected failure before editing the implementation. Keep test and fix edits
  separate so the failure is real, then confirm the same test passes.
- **Implementation changes:** run both `remote_desktop.rdp.wire.tests` and
  `remote_desktop.rdp.e2e` in Debug and Release, and verify
  `JoyeerRemoteDesktopApp` builds and passes `codesign --verify --deep --strict`.
  Report any unrun or blocked gates (such as live macOS GUI checks when
  Accessibility / Screen Recording grants are unavailable) explicitly.

## Commits and pull requests

- Do NOT add `Co-Authored-By` trailers to commits.
- Do NOT add an `LLM Disclosure` section or mention any specific AI model,
  agent, or AI tool version information in commit messages or pull request
  descriptions.
