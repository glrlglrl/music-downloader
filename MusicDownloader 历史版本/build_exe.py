"""Build a portable single EXE; run using the build virtual environment."""
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"


def bundle(name, entry, output, *options):
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onefile", "--name", name, "--distpath", str(output),
        "--workpath", str(BUILD / name), "--specpath", str(BUILD),
        "--paths", str(ROOT / "程序"), *options, str(ROOT / "程序" / entry),
    ], cwd=ROOT, check=True)


def main():
    BUILD.mkdir(exist_ok=True)
    DIST.mkdir(exist_ok=True)
    bundle("MusicDownloaderWorker", "worker_entry.py", BUILD / "worker",
           "--console", "--collect-all", "selenium")
    bundle("音乐下载器", "MusicDownloader.py", DIST, "--windowed",
           "--add-binary", f"{BUILD / 'worker' / 'MusicDownloaderWorker.exe'};.",
           "--add-data", f"{ROOT / '开启Edge调试模式.bat'};.")
    # Root copy reuses the user's existing data; distribution contains no personal data.
    shutil.copy2(DIST / "音乐下载器.exe", ROOT / "音乐下载器.exe")
    shutil.copy2(ROOT / "EXE使用说明.txt", DIST / "EXE使用说明.txt")
    with zipfile.ZipFile(DIST / "音乐下载器-Windows-x64.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("音乐下载器.exe", "EXE使用说明.txt"):
            z.write(DIST / name, f"音乐下载器/{name}")
    print("Built:", ROOT / "音乐下载器.exe")


if __name__ == "__main__":
    main()
