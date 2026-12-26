"""Build the Joyeer executable; Xcode owns the app bundle and its signature."""

import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build


def main() -> None:
    env = os.environ
    repo_root = Path(env["SRCROOT"]).resolve()
    release = env.get("CONFIGURATION", "Release") != "Debug"
    fern = build.resolve_fern(env.get("JOYEER_FERN") or None, repo_root)
    bin_dir = Path(env["TARGET_TEMP_DIR"]) / "joyeer" / "bin"
    built = build.build_executable(repo_root, fern, bin_dir, release=release)

    destination = Path(env["TARGET_BUILD_DIR"]) / env["EXECUTABLE_PATH"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, destination)


if __name__ == "__main__":
    main()
