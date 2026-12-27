"""Build the flat AURAL Studio portable application without touching the source project."""
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
NAME = "AURAL音律音乐下载器"


def make_icon():
    image = Image.new("RGBA", (256, 256), "#5B62D6")
    draw = ImageDraw.Draw(image)
    for x, top, bottom in ((68, 110, 156), (94, 76, 190), (120, 52, 214),
                           (146, 84, 182), (172, 106, 160)):
        draw.rectangle((x, top, x + 12, bottom), fill="#FFFFFF")
    image.save(BUILD / "aural.ico", sizes=[(16, 16), (24, 24), (32, 32),
                                         (48, 48), (64, 64), (128, 128), (256, 256)])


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
    make_icon()
    bundle("MusicDownloaderWorker", "worker_entry.py", BUILD / "worker",
           "--console", "--collect-all", "selenium")
    bundle(NAME, "MusicDownloader.py", DIST, "--windowed",
           "--icon", str(BUILD / "aural.ico"),
           "--add-binary", f"{BUILD / 'worker' / 'MusicDownloaderWorker.exe'};.",
           "--add-data", f"{ROOT / '开启Edge调试模式.bat'};.")
    shutil.copy2(DIST / f"{NAME}.exe", ROOT / f"{NAME}.exe")
    shutil.copy2(ROOT / "使用说明.txt", DIST / "使用说明.txt")
    with zipfile.ZipFile(DIST / "AURAL音律-Windows-x64.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name in (f"{NAME}.exe", "使用说明.txt"):
            z.write(DIST / name, f"AURAL音律/{name}")
    print("Built:", ROOT / f"{NAME}.exe")


if __name__ == "__main__":
    main()
