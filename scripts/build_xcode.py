"""Build the Joyeer executable; Xcode owns the app bundle and its signature."""

import os
from pathlib import Path
import shutil
import subprocess


def main() -> None:
    env = os.environ.copy()
    env["PATH"] += os.pathsep + os.pathsep.join(("/opt/homebrew/bin", "/usr/local/bin"))
    build = Path(env["TARGET_TEMP_DIR"]) / "joyeer"
    configure = [
        "cmake", "-S", env["SRCROOT"], "-B", str(build), "-G", "Ninja",
        f"-DCMAKE_BUILD_TYPE={env['CONFIGURATION']}",
    ]
    if env.get("JOYEER_FERN"):
        configure.append(f"-DJOYEER_FERN:FILEPATH={env['JOYEER_FERN']}")
    subprocess.run(configure, env=env, check=True)
    subprocess.run(
        ["cmake", "--build", str(build), "--target", "JoyeerRemoteDesktopExecutable"],
        env=env, check=True,
    )
    destination = Path(env["TARGET_BUILD_DIR"]) / env["EXECUTABLE_PATH"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(build / "bin" / env["EXECUTABLE_NAME"], destination)


if __name__ == "__main__":
    main()
