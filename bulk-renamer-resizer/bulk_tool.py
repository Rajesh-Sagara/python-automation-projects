#!/usr/bin/env python3
"""
Bulk Renamer + Image Resizer
============================
Three sub-commands:

  rename  Rename many files at once (numbering, find/replace, prefix/suffix,
          lowercase, date prefix). Always previews first; supports --dry-run.
  undo    Revert the last rename batch in a folder.
  resize  Resize / compress / convert every image in a folder (originals untouched).

Examples
--------
  python bulk_tool.py rename photos --seq holiday --digits 3 --dry-run
  python bulk_tool.py rename docs --replace " " "_" --lower
  python bulk_tool.py undo photos
  python bulk_tool.py resize photos --width 1280 --format webp --quality 80
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger("bulk")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
LOG_NAME = ".rename_log.json"
FORMAT_EXT = {"jpg": ".jpg", "jpeg": ".jpg", "png": ".png", "webp": ".webp"}
PIL_FORMAT = {".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


# =====================================================================
# Helpers
# =====================================================================
def natural_key(path: Path):
    """Sort 'img2' before 'img10'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name)]


def list_files(folder: Path, recursive: bool = False, exts: set[str] | None = None) -> list[Path]:
    if not folder.is_dir():
        raise NotADirectoryError(f"Not a folder: {folder}")
    items = folder.rglob("*") if recursive else folder.iterdir()
    files = [p for p in items if p.is_file() and not p.name.startswith(".")]
    if exts:
        files = [p for p in files if p.suffix.lower() in exts]
    return sorted(files, key=natural_key)


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# =====================================================================
# Renaming
# =====================================================================
@dataclass
class RenameOptions:
    seq: str | None = None          # sequential naming: <seq>_001.ext
    start: int = 1
    digits: int = 3
    replace: tuple[str, str] | None = None
    underscores: bool = False       # spaces -> underscores
    lower: bool = False
    date_prefix: bool = False       # YYYYMMDD_ from file modified time
    add_prefix: str = ""
    add_suffix: str = ""


def make_name(path: Path, number: int, o: RenameOptions) -> str:
    stem = path.stem
    if o.seq:
        stem = f"{o.seq}_{number:0{o.digits}d}"
    else:
        if o.replace:
            stem = stem.replace(*o.replace)
        if o.underscores:
            stem = re.sub(r"\s+", "_", stem)
    if o.date_prefix:
        stem = f"{datetime.fromtimestamp(path.stat().st_mtime):%Y%m%d}_{stem}"
    stem = f"{o.add_prefix}{stem}{o.add_suffix}"
    name = stem + path.suffix
    return name.lower() if o.lower else name


def plan_renames(files: list[Path], o: RenameOptions) -> list[tuple[Path, Path]]:
    """Work out (old, new) pairs and refuse anything that would overwrite a file."""
    plan = []
    for i, f in enumerate(files, start=o.start):
        new = f.with_name(make_name(f, i, o))
        if new != f:
            plan.append((f, new))

    clashes = [d.name for d, n in Counter(d for _, d in plan).items() if n > 1]
    if clashes:
        raise ValueError(f"Several files would get the same name: {', '.join(clashes[:5])}")
    sources = {s for s, _ in plan}
    for _, dst in plan:
        if dst.exists() and dst not in sources:
            raise ValueError(f"'{dst.name}' already exists - refusing to overwrite")
    return plan


def apply_renames(plan: list[tuple[Path, Path]], folder: Path) -> None:
    """Two-phase rename (old -> temp -> new) so swaps/overlaps are safe; rolls back on error."""
    if not plan:
        return
    tag = uuid.uuid4().hex[:8]
    staged = []  # (temp, original, final)
    try:
        for src, dst in plan:
            tmp = src.with_name(f".{tag}_{src.name}.tmp")
            src.rename(tmp)
            staged.append((tmp, src, dst))
        finished = []
        for tmp, src, dst in staged:
            tmp.rename(dst)
            finished.append((tmp, src, dst))
    except OSError as exc:
        log.error("Rename failed (%s) - rolling back", exc)
        for tmp, src, dst in staged:
            if dst.exists() and not tmp.exists():
                dst.rename(src)
            elif tmp.exists():
                tmp.rename(src)
        raise

    log_path = folder / LOG_NAME
    history = json.loads(log_path.read_text()) if log_path.exists() else []
    history.append(
        {
            "time": datetime.now().isoformat(timespec="seconds"),
            "renames": [{"from": str(s), "to": str(d)} for s, d in plan],
        }
    )
    log_path.write_text(json.dumps(history, indent=2))


def undo_last(folder: Path) -> int:
    log_path = folder / LOG_NAME
    if not log_path.exists():
        raise FileNotFoundError("Nothing to undo in this folder (no rename log found).")
    history = json.loads(log_path.read_text())
    batch = history.pop()
    restored = 0
    for item in reversed(batch["renames"]):
        src, dst = Path(item["from"]), Path(item["to"])
        if dst.exists() and not src.exists():
            dst.rename(src)
            restored += 1
        else:
            log.warning("Skipped %s (missing, or original name is taken)", dst.name)
    if history:
        log_path.write_text(json.dumps(history, indent=2))
    else:
        log_path.unlink()
    return restored


def cmd_rename(args) -> int:
    folder = Path(args.folder)
    exts = {e if e.startswith(".") else f".{e}" for e in (x.lower() for x in args.ext)} if args.ext else None
    files = list_files(folder, args.recursive, exts)
    if not files:
        print("No matching files found.")
        return 0

    opts = RenameOptions(
        seq=args.seq, start=args.start, digits=args.digits,
        replace=tuple(args.replace) if args.replace else None,
        underscores=args.underscores, lower=args.lower, date_prefix=args.date_prefix,
        add_prefix=args.add_prefix, add_suffix=args.add_suffix,
    )
    plan = plan_renames(files, opts)
    if not plan:
        print("Nothing to change - every file already has the target name.")
        return 0

    shown = plan if args.dry_run else plan[:20]
    for src, dst in shown:
        print(f"  {src.name}  ->  {dst.name}")
    if len(shown) < len(plan):
        print(f"  ... and {len(plan) - len(shown)} more")

    if args.dry_run:
        print(f"\nDry run: {len(plan)} file(s) would be renamed. Nothing was changed.")
        return 0
    if not args.yes and input(f"\nRename {len(plan)} file(s)? [y/N] ").strip().lower() != "y":
        print("Cancelled.")
        return 0

    apply_renames(plan, folder)
    print(f"Renamed {len(plan)} file(s). Undo with: python bulk_tool.py undo \"{folder}\"")
    return 0


def cmd_undo(args) -> int:
    restored = undo_last(Path(args.folder))
    print(f"Restored {restored} file name(s).")
    return 0


# =====================================================================
# Resizing
# =====================================================================
def target_size(w: int, h: int, width=None, height=None, percent=None, upscale=False) -> tuple[int, int]:
    """Return the new (w, h), keeping the aspect ratio. Both width+height = fit inside the box."""
    if percent:
        scale = percent / 100
    elif width and height:
        scale = min(width / w, height / h)
    elif width:
        scale = width / w
    elif height:
        scale = height / h
    else:
        scale = 1.0
    if scale > 1 and not upscale:
        scale = 1.0
    return max(1, round(w * scale)), max(1, round(h * scale))


def resize_image(src: Path, dst_dir: Path, args) -> tuple[Path, int, int]:
    """Resize one image. Returns (output path, size before, size after) in bytes."""
    out_ext = FORMAT_EXT[args.format] if args.format else (".jpg" if src.suffix.lower() == ".jpeg" else src.suffix.lower())
    if out_ext not in PIL_FORMAT:
        out_ext = ".png"  # bmp/tiff -> png
    dst = dst_dir / f"{src.stem}{out_ext}"

    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)  # respect phone-camera rotation
        new_size = target_size(*im.size, args.width, args.height, args.percent, args.upscale)
        if new_size != im.size:
            im = im.resize(new_size, Image.Resampling.LANCZOS)

        save_kwargs = {}
        if out_ext == ".jpg":
            if im.mode in ("RGBA", "LA", "P"):  # JPEG has no transparency: flatten on white
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, "white")
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            save_kwargs = {"quality": args.quality, "optimize": True}
        elif out_ext == ".webp":
            save_kwargs = {"quality": args.quality}
        else:
            save_kwargs = {"optimize": True}
        im.save(dst, PIL_FORMAT[out_ext], **save_kwargs)  # metadata (EXIF/GPS) is not copied
    return dst, src.stat().st_size, dst.stat().st_size


def cmd_resize(args) -> int:
    folder = Path(args.folder)
    files = list_files(folder, exts=IMAGE_EXTS)
    if not files:
        print("No images found.")
        return 0
    if not any((args.width, args.height, args.percent, args.format)):
        raise ValueError("Give at least one of --width, --height, --percent or --format")

    out_dir = Path(args.output) if args.output else folder / "resized"
    out_dir.mkdir(parents=True, exist_ok=True)

    ok = failed = before = after = 0
    for f in files:
        try:
            dst, b, a = resize_image(f, out_dir, args)
            ok, before, after = ok + 1, before + b, after + a
            print(f"  {f.name} -> {dst.name}  ({human_size(b)} -> {human_size(a)})")
        except (UnidentifiedImageError, OSError) as exc:
            failed += 1
            log.warning("Skipped %s: %s", f.name, exc)

    saved = (1 - after / before) * 100 if before else 0
    print(f"\nDone: {ok} image(s) -> {out_dir}  |  {human_size(before)} -> {human_size(after)} ({saved:.0f}% smaller)")
    if failed:
        print(f"{failed} file(s) skipped (see warnings above).")
    return 0 if ok or not failed else 1


# =====================================================================
# CLI
# =====================================================================
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Bulk file renamer and image resizer.")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("rename", help="Rename files in a folder")
    r.add_argument("folder")
    r.add_argument("--seq", metavar="NAME", help="Sequential names: NAME_001.ext, NAME_002.ext ...")
    r.add_argument("--start", type=int, default=1, help="First number for --seq (default 1)")
    r.add_argument("--digits", type=int, default=3, help="Zero-padding for --seq (default 3)")
    r.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"), help="Replace text in file names")
    r.add_argument("--underscores", action="store_true", help="Turn spaces into underscores")
    r.add_argument("--lower", action="store_true", help="Lowercase the whole name")
    r.add_argument("--date-prefix", action="store_true", help="Prefix with file modified date (YYYYMMDD_)")
    r.add_argument("--add-prefix", default="", metavar="TEXT")
    r.add_argument("--add-suffix", default="", metavar="TEXT", help="Added before the extension")
    r.add_argument("--ext", nargs="+", metavar="EXT", help="Only these extensions, e.g. --ext jpg png")
    r.add_argument("--recursive", action="store_true", help="Include sub-folders")
    r.add_argument("--dry-run", action="store_true", help="Show what would happen, change nothing")
    r.add_argument("-y", "--yes", action="store_true", help="Skip the confirmation prompt")
    r.set_defaults(func=cmd_rename)

    u = sub.add_parser("undo", help="Undo the last rename batch in a folder")
    u.add_argument("folder")
    u.set_defaults(func=cmd_undo)

    z = sub.add_parser("resize", help="Resize / compress / convert images")
    z.add_argument("folder")
    z.add_argument("-o", "--output", help="Output folder (default: <folder>/resized)")
    z.add_argument("--width", type=int, help="Max width in px (keeps aspect ratio)")
    z.add_argument("--height", type=int, help="Max height in px (keeps aspect ratio)")
    z.add_argument("--percent", type=float, help="Scale to this percent, e.g. 50")
    z.add_argument("--format", choices=sorted(FORMAT_EXT), help="Convert to this format")
    z.add_argument("--quality", type=int, default=85, help="JPEG/WebP quality 1-95 (default 85)")
    z.add_argument("--upscale", action="store_true", help="Allow enlarging small images")
    z.set_defaults(func=cmd_resize)
    return p


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (NotADirectoryError, FileNotFoundError, ValueError, OSError) as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
