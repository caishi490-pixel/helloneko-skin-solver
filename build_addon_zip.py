"""Deterministic packager for installing HelloNeko Local Skin Repair into Blender 4.2+ / 5.x."""

from __future__ import annotations

import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
PKG_DIR = ROOT / "hello_neko_skin_repair"
DIST_DIR = ROOT / "dist"
OUT_ZIP = DIST_DIR / "hello_neko_skin_repair.zip"


def build_zip() -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p for p in PKG_DIR.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    )
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            arcname = f"hello_neko_skin_repair/{file_path.relative_to(PKG_DIR).as_posix()}"
            info = zipfile.ZipInfo(arcname, date_time=(2026, 12, 23, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, file_path.read_bytes())

    sha = hashlib.sha256(OUT_ZIP.read_bytes()).hexdigest()
    print(f"Built {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes, {len(files)} files, sha256={sha})")
    return OUT_ZIP


if __name__ == "__main__":
    build_zip()
