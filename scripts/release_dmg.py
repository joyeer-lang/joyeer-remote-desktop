#!/usr/bin/env python3
"""Build, test, sign, and optionally notarize a release DMG in one command."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from typing import Dict, Optional

DEVELOPER_ID_REQ = (
    "anchor apple generic and "
    "certificate leaf[field.1.2.840.113635.100.6.1.13] exists"
)
VERSION_RE = re.compile(r"[0-9]+(?:\.[0-9]+)*")
TEAM_RE = re.compile(r"\"Developer ID Application:.*?\(([A-Z0-9]{10})\)\"")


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


def candidate_repo_parents(repo_root: Path) -> list[Path]:
    parents = [repo_root.parent]
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if proc.returncode == 0:
        common_dir = Path(proc.stdout.strip())
        # For a normal checkout or worktree, common_dir is <main-repo>/.git.
        if common_dir.name == ".git":
            main_parent = common_dir.parent.parent
            if main_parent not in parents:
                parents.append(main_parent)
    return parents


def resolve_fern(cli_value: Optional[str], xcconfig: Dict[str, str], repo_root: Path) -> Path:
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


def resolve_team(cli_value: Optional[str], xcconfig: Dict[str, str]) -> str:
    explicit = cli_value or os.environ.get("DEVELOPMENT_TEAM") or xcconfig.get("DEVELOPMENT_TEAM")
    if explicit:
        return explicit

    proc = subprocess.run(
        ["security", "find-identity", "-v", "-p", "codesigning"],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    )
    teams = sorted(set(TEAM_RE.findall(proc.stdout)))
    if len(teams) == 1:
        return teams[0]
    if not teams:
        raise SystemExit(
            "error: no valid 'Developer ID Application' certificate found in keychain. "
            "Install one or pass --team TEAM_ID."
        )
    raise SystemExit(
        f"error: multiple Developer ID teams found ({', '.join(teams)}). "
        "Pass --team TEAM_ID or set DEVELOPMENT_TEAM in Local.xcconfig."
    )


def read_bundle_version(repo_root: Path) -> str:
    plist_path = repo_root / "rdp" / "server" / "Info.plist"
    info = plistlib.loads(plist_path.read_bytes())
    version = info.get("CFBundleShortVersionString", "")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise SystemExit(f"error: invalid CFBundleShortVersionString in {plist_path}: {version!r}")
    return version


def write_checksum(dmg_path: Path, checksum_path: Path) -> str:
    digest = hashlib.sha256(dmg_path.read_bytes()).hexdigest()
    checksum_path.write_text(f"{digest}  {dmg_path.name}\n", encoding="utf-8")
    return digest


def verify_dmg(dmg_path: Path, checksum_path: Path) -> str:
    subprocess.run(
        ["codesign", "--verify", "--strict", f"-R={DEVELOPER_ID_REQ}", str(dmg_path)],
        check=True,
    )
    subprocess.run(["hdiutil", "verify", "-quiet", str(dmg_path)], check=True)
    expected = checksum_path.read_text(encoding="utf-8").strip()
    digest = hashlib.sha256(dmg_path.read_bytes()).hexdigest()
    actual = f"{digest}  {dmg_path.name}"
    if expected != actual:
        raise SystemExit(
            f"error: {checksum_path} mismatch:\n  expected: {expected}\n  actual:   {actual}"
        )
    return digest


def run_release_tests(repo_root: Path, fern: Path) -> None:
    print("==> Running Release wire tests", flush=True)
    subprocess.run(
        [str(fern), "test", "--release", "--workspace", "workspace.toml"],
        cwd=repo_root,
        check=True,
    )
    print("==> Running Release macOS hardware E2E tests", flush=True)
    subprocess.run(
        [str(fern), "test", "--release", "--manifest-path", "tests/rdp_e2e/project.toml"],
        cwd=repo_root,
        check=True,
    )


def notarize_dmg(dmg_path: Path, checksum_path: Path, profile: str) -> None:
    print(f"==> Submitting {dmg_path.name} for Apple notarization (profile: {profile})", flush=True)
    proc = subprocess.run(
        [
            "xcrun",
            "notarytool",
            "submit",
            str(dmg_path),
            "--keychain-profile",
            profile,
            "--wait",
            "--output-format",
            "json",
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout, file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"error: notarytool submit failed with exit code {proc.returncode}")

    result = json.loads(proc.stdout)
    sub_id = result.get("id", "")
    status = result.get("status", "Unknown")
    print(f"    Submission {sub_id}: {status}", flush=True)
    if status != "Accepted":
        if sub_id:
            log = subprocess.run(
                ["xcrun", "notarytool", "log", sub_id, "--keychain-profile", profile],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            if log.stdout:
                print(log.stdout, file=sys.stderr)
        raise SystemExit(f"error: Apple notarization failed with status {status!r}")

    print(f"==> Stapling notarization ticket to {dmg_path.name}", flush=True)
    subprocess.run(["xcrun", "stapler", "staple", str(dmg_path)], check=True)
    subprocess.run(["xcrun", "stapler", "validate", str(dmg_path)], check=True)
    write_checksum(dmg_path, checksum_path)


def main(argv: Optional[list[str]] = None) -> int:
    if sys.platform != "darwin":
        raise SystemExit("error: release_dmg.py must be run on macOS.")

    parser = argparse.ArgumentParser(
        description="Build, verify, and package a Developer ID signed release DMG."
    )
    parser.add_argument(
        "--version",
        help="Verify rdp/server/Info.plist CFBundleShortVersionString matches this version.",
    )
    parser.add_argument("--fern", help="Path to the fern executable.")
    parser.add_argument("--team", help="Apple Developer Team ID for Developer ID signing.")
    parser.add_argument(
        "--notary-profile",
        help="Optional notarytool keychain profile name; submits, staples, and updates SHA256SUMS.txt.",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip Release wire and E2E test suites.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parent.parent
    version = read_bundle_version(repo_root)
    if args.version is not None and args.version != version:
        raise SystemExit(
            f"error: requested --version {args.version!r} does not match "
            f"rdp/server/Info.plist CFBundleShortVersionString {version!r}."
        )

    xcconfig = parse_xcconfig(repo_root / "Local.xcconfig")
    fern = resolve_fern(args.fern, xcconfig, repo_root)
    team = resolve_team(args.team, xcconfig)

    release_dir = repo_root / "out" / "release"
    derived_dir = repo_root / "out" / "release-derived"
    print(f"==> Building Joyeer Remote Desktop v{version} (team={team}, fern={fern})", flush=True)
    subprocess.run(
        [
            "xcodebuild",
            "-project",
            str(repo_root / "JoyeerRemoteDesktop.xcodeproj"),
            "-scheme",
            "PackageDMG",
            "-configuration",
            "Release",
            "-derivedDataPath",
            str(derived_dir),
            f"DEVELOPMENT_TEAM={team}",
            f"JOYEER_FERN={fern}",
            "build",
        ],
        cwd=repo_root,
        check=True,
    )

    if not args.skip_tests:
        run_release_tests(repo_root, fern)

    dmg_path = release_dir / f"Joyeer-Remote-Desktop-{version}-arm64.dmg"
    checksum_path = release_dir / "SHA256SUMS.txt"
    if not dmg_path.is_file() or not checksum_path.is_file():
        raise SystemExit(f"error: expected release outputs missing in {release_dir}")

    notarized = False
    if args.notary_profile:
        notarize_dmg(dmg_path, checksum_path, args.notary_profile)
        notarized = True

    digest = verify_dmg(dmg_path, checksum_path)
    size_mib = dmg_path.stat().st_size / (1024 * 1024)

    print("")
    print(f"Release DMG ready: {dmg_path} ({size_mib:.2f} MiB)")
    print(f"SHA-256:           {digest}")
    print(f"Checksums file:    {checksum_path}")
    print(f"Notarized:         {'yes (stapled)' if notarized else 'no (Developer ID signed only)'}")
    if not notarized:
        print("")
        print("Before publishing publicly, notarize and staple the DMG (optional if internal):")
        print(
            f"  xcrun notarytool submit \"{dmg_path}\" --keychain-profile <profile> --wait && "
            f"xcrun stapler staple \"{dmg_path}\" && "
            f"(cd \"{release_dir}\" && shasum -a 256 \"{dmg_path.name}\" > SHA256SUMS.txt)"
        )
    print("")
    print("Publish to GitHub Releases:")
    print(
        f"  gh release create v{version} \"{dmg_path}\" \"{checksum_path}\" "
        f"--title \"Joyeer Remote Desktop v{version}\" --generate-notes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
