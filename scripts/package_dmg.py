"""Package the signed Xcode Release product without submitting it to Apple."""

import hashlib
import os
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile


def main() -> None:
    if os.environ["CONFIGURATION"] != "Release":
        raise SystemExit("error: PackageDMG requires the Release configuration.")

    app = Path(os.environ["SCRIPT_INPUT_FILE_0"]).resolve(strict=True)
    release = Path(os.environ["SRCROOT"]) / "out" / "release"
    developer_id = "anchor apple generic and certificate leaf[field.1.2.840.113635.100.6.1.13] exists"
    subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", "-R=" + developer_id, app], check=True
    )
    entitlements = subprocess.run(
        ["codesign", "-d", "--entitlements", "-", "--xml", app],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ).stdout
    if entitlements:
        ent_dict = plistlib.loads(entitlements)
        if ent_dict.get("com.apple.security.get-task-allow"):
            raise SystemExit(
                "error: Release app has com.apple.security.get-task-allow enabled "
                "(set CODE_SIGN_INJECT_BASE_ENTITLEMENTS = NO for Release)."
            )
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    version = info["CFBundleShortVersionString"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
        raise SystemExit(f"error: Invalid CFBundleShortVersionString: {version!r}")
    executable = app / "Contents/MacOS" / info["CFBundleExecutable"]
    archs = subprocess.run(
        ["lipo", "-archs", executable], check=True, text=True, stdout=subprocess.PIPE
    ).stdout.split()
    filename = f"{app.stem.replace(' ', '-')}-{version}-{'-'.join(archs)}.dmg"

    release.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=release) as temp:
        work = Path(temp)
        root = work / "root"
        root.mkdir()
        subprocess.run(["ditto", app, root / app.name], check=True)
        (root / "Applications").symlink_to("/Applications")

        # codesign accepts the leaf certificate's SHA-1 fingerprint as an exact identity.
        subprocess.run(
            ["codesign", "--display", f"--extract-certificates={work}/cert", app], check=True
        )
        identity = hashlib.sha1((work / "cert0").read_bytes()).hexdigest()
        dmg = work / filename
        subprocess.run(
            ["diskutil", "image", "create", "from", "--volumeName", app.stem,
             "--format", "UDZO", root, dmg],
            check=True,
        )
        subprocess.run(["codesign", "--sign", identity, "--timestamp", dmg], check=True)
        subprocess.run(["codesign", "--verify", "--strict", "-R=" + developer_id, dmg], check=True)
        subprocess.run(["hdiutil", "verify", "-quiet", dmg], check=True)

        checksum = work / "SHA256SUMS.txt"
        digest = hashlib.sha256(dmg.read_bytes()).hexdigest()
        checksum.write_text(f"{digest}  {filename}\n", encoding="utf-8")
        dmg.replace(release / filename)
        checksum.replace(release / checksum.name)
    print(f"Signed DMG (not notarized): {release / filename}")


if __name__ == "__main__":
    main()
