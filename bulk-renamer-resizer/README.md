# Bulk Renamer + Image Resizer

A command-line tool that renames hundreds of files safely and shrinks/converts whole folders of images in one run.

**Problem it solves:** messy camera file names (`IMG_4821.JPG`) and 4 MB photos that are too big to email or upload. Do both in seconds instead of by hand.

## Features
**Renamer**
- Sequential names (`holiday_001.jpg`), find/replace, spaces to underscores, lowercase, date prefix, custom prefix/suffix
- Natural sorting (`img2` comes before `img10`)
- `--dry-run` preview and a confirmation prompt before anything changes
- Refuses to overwrite existing files or create duplicate names
- Two-phase renaming with automatic rollback on error
- `undo` command restores the previous names

**Image resizer**
- Resize by width, height (aspect ratio kept), or percent; never upscales unless asked
- Convert between JPG / PNG / WebP and set quality
- Fixes phone-photo rotation (EXIF), flattens transparency for JPG, writes to a separate folder (originals untouched)
- Strips EXIF/GPS metadata from the output (handy for privacy)
- Prints size saved

## Setup
```bash
pip install -r requirements.txt
```

## Usage
```bash
# Rename
python bulk_tool.py rename photos --seq holiday --digits 3 --dry-run   # preview
python bulk_tool.py rename photos --seq holiday --ext jpg png          # asks to confirm
python bulk_tool.py rename docs --replace " " "_" --lower -y           # no prompt
python bulk_tool.py rename reports --date-prefix --add-suffix _final
python bulk_tool.py undo photos                                        # revert last batch

# Resize
python bulk_tool.py resize photos --width 1280
python bulk_tool.py resize photos --width 1280 --format webp --quality 80 -o web_ready
python bulk_tool.py resize photos --percent 50
```

Example output:
```
  IMG 0001.JPG -> IMG 0001.jpg  (3.2 MB -> 429.9 KB)
Done: 4 image(s) -> photos/resized  |  9.5 MB -> 1.3 MB (87% smaller)
```

## Tests
```bash
python -m pytest -q
```

## Ideas to extend
- Rename photos using the EXIF "date taken" instead of modified time
- Add a watermark option
- Tkinter drag-and-drop GUI, or package as an `.exe` with PyInstaller

## Tech
Python, Pillow, argparse, pathlib
