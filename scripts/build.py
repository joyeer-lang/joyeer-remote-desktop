#!/usr/bin/env python3
"""Build Joyeer Remote Desktop on macOS using Fern."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Dict, List, Optional


def parse_xcconfig(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("//", 1)[0].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip()
    return values


def candidate_repo_parents(repo_root: Path) -> List[Path]:
    parents = [repo_root.parent]
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if proc.returncode == 0:
        common_dir = Path(proc.stdout.strip())
        if common_dir.name == ".git":
            main_parent = common_dir.parent.parent
            if main_parent not in parents:
                parents.append(main_parent)
    return parents


def resolve_fern(cli_value: Optional[str], repo_root: Path) -> Path:
    xcconfig = parse_xcconfig(repo_root / "Local.xcconfig")
    explicit = cli_value or os.environ.get("JOYEER_FERN") or xcconfig.get("JOYEER_FERN")
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_file():
            raise SystemExit(f"error: fern executable not found: {path}")
        return path

    on_path = shutil.which("fern")
    if on_path:
        return Path(on_path).resolve()

    for parent in candidate_repo_parents(repo_root):
        for sibling in ("joyeer-lang", "joyeer"):
            candidate = parent / sibling / "out" / "build" / "macos-release" / "bin" / "fern"
            if candidate.is_file():
                return candidate.resolve()

    raise SystemExit(
        "error: could not find fern. Pass --fern /path/to/fern or set JOYEER_FERN."
    )


def build_executable(
    repo_root: Path,
    fern: Path,
    bin_dir: Path,
    release: bool = True,
    native_lib_dirs: Optional[List[str]] = None,
) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    cmd = [str(fern), "build"]
    if release:
        cmd.append("--release")
    for lib_dir in native_lib_dirs or []:
        cmd.extend(["--native-lib-dir", lib_dir])
    cmd.extend([
        "--manifest-path",
        str(repo_root / "rdp" / "server" / "project.toml"),
        "--bin-dir",
        str(bin_dir),
    ])
    subprocess.run(cmd, cwd=repo_root, check=True)
    executable = bin_dir / "remote-desktop-rdp-server"
    if not executable.is_file():
        raise SystemExit(f"error: expected built executable missing: {executable}")
    return executable


def build_app(
    repo_root: Path,
    fern: Path,
    output_dir: Path,
    release: bool = True,
    codesign_identity: str = "-",
    native_lib_dirs: Optional[List[str]] = None,
) -> Path:
    executable = build_executable(
        repo_root,
        fern,
        output_dir / "bin",
        release=release,
        native_lib_dirs=native_lib_dirs,
    )
    app = output_dir / "Joyeer Remote Desktop.app"
    macos_dir = app / "Contents" / "MacOS"
    resources_dir = app / "Contents" / "Resources"
    macos_dir.mkdir(parents=True, exist_ok=True)
    resources_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(repo_root / "rdp" / "server" / "Info.plist", app / "Contents" / "Info.plist")
    shutil.copy2(repo_root / "rdp" / "server" / "AppIcon.icns", resources_dir / "AppIcon.icns")
    shutil.copy2(executable, macos_dir / "remote-desktop-rdp-server")

    subprocess.run(
        ["/usr/bin/codesign", "--force", "--sign", codesign_identity, str(app)],
        check=True,
    )
    return app


def main(argv: Optional[List[str]] = None) -> int:
    if sys.platform != "darwin":
        raise SystemExit("error: macOS RDP server build is only supported on macOS.")

    parser = argparse.ArgumentParser(
        description="Build Joyeer Remote Desktop with Fern and optionally package the macOS .app."
    )
    parser.add_argument(
        "--target",
        choices=("app", "executable"),
        default="app",
        help="Build target: 'app' (default) or 'executable'.",
    )
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--release", action="store_true", help="Build in Release mode (default).")
    profile.add_argument("--debug", action="store_true", help="Build in Debug mode.")
    parser.add_argument("--fern", help="Path to the fern executable.")
    parser.add_argument(
        "--output-dir",
        default="out/build",
        help="Output directory for built artifacts (default: out/build).",
    )
    parser.add_argument(
        "--codesign-identity",
        default="-",
        help="Code signing identity for Joyeer Remote Desktop.app (default: '-' for ad-hoc).",
    )
    parser.add_argument(
        "--native-lib-dir",
        action="append",
        default=[],
        help="Additional search directory forwarded to fern --native-lib-dir (repeatable).",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parent.parent
    release = not args.debug
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = repo_root / output_dir

    fern = resolve_fern(args.fern, repo_root)
    if args.target == "executable":
        exe = build_executable(
            repo_root,
            fern,
            output_dir / "bin",
            release=release,
            native_lib_dirs=args.native_lib_dir,
        )
        print(f"Built executable: {exe}")
        return 0

    app = build_app(
        repo_root,
        fern,
        output_dir,
        release=release,
        codesign_identity=args.codesign_identity,
        native_lib_dirs=args.native_lib_dir,
    )
    print(f"Built app: {app}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
