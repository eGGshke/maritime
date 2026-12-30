"""Упаковка общей панели без npm, Node.js и сетевых зависимостей."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "maritime-actuators.foxe"
FILES = ("package.json", "index.js")

if __name__ == "__main__":
    with ZipFile(ARCHIVE, "w", ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, name)
    print(ARCHIVE)
