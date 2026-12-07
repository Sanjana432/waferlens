"""A bounded interface to the native defect analyzer."""
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "web"
BINARY = ROOT / "build" / ("waferlens.exe" if os.name == "nt" else "waferlens")
MAX_CSV_BYTES = 100_000
MIN_AXIS = 3
MAX_AXIS = 81
HEADER = ["x", "y", "result"]

SAMPLES = {
    "edge": ("Edge band", "An arc of failures near the outer boundary, plus isolated sites."),
    "center": ("Center patch", "A compact group of inner-wafer failures amid a mostly passing map."),
    "diagonal": ("Diagonal residue", "A diagonal chain changes group size when diagonal contact is allowed."),
}


def build(compiler=None):
    compiler = compiler or os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        raise RuntimeError("Install a C++17 compiler or set CXX to its executable path.")
    BINARY.parent.mkdir(exist_ok=True)
    flags = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Wpedantic"]
    if os.name == "nt":
        flags.extend(["-static-libgcc", "-static-libstdc++"])
    subprocess.run(
        [compiler, *flags, str(ROOT / "native" / "cluster.cpp"), "-o", str(BINARY)],
        check=True,
    )
    return BINARY


def validate_settings(width, height, neighbors):
    if any(type(axis) is not int or not MIN_AXIS <= axis <= MAX_AXIS for axis in (width, height)):
        raise ValueError("Width and height must be whole numbers from 3 to 81.")
    if type(neighbors) is not int or neighbors not in (4, 8):
        raise ValueError("Choose 4- or 8-neighbor grouping.")


def parse_csv(source, width, height):
    if not isinstance(source, str) or len(source.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError("Use a UTF-8 scan no larger than 100 KB.")
    reader = csv.reader(io.StringIO(source.removeprefix("\ufeff"), newline=""), strict=True)
    sites = {}
    try:
        header = next(reader, [])
        if [part.strip().lower() for part in header] != HEADER:
            raise ValueError("The CSV header must be x,y,result.")
        for row in reader:
            if not row:
                continue
            line = reader.line_num
            if len(row) != 3:
                raise ValueError(f"Expected three columns on line {line}.")
            x_raw, y_raw, result = (cell.strip() for cell in row)
            if not all(re.fullmatch(r"[0-9]{1,2}", value) for value in (x_raw, y_raw)):
                raise ValueError(f"Use nonnegative whole coordinates on line {line}.")
            x, y = int(x_raw), int(y_raw)
            if x >= width or y >= height:
                raise ValueError(f"Die ({x}, {y}) is outside the selected grid.")
            if (x, y) in sites:
                raise ValueError(f"Die ({x}, {y}) appears more than once.")
            status = result.lower()
            if status not in ("pass", "fail"):
                raise ValueError(f"Use pass or fail on line {line}.")
            sites[x, y] = int(status == "fail")
    except csv.Error as exc:
        raise ValueError(f"Malformed CSV near line {reader.line_num}.") from exc
    if not sites:
        raise ValueError("Add at least one measured die.")
    return sites


def analyze(source, width, height, neighbors):
    validate_settings(width, height, neighbors)
    sites = parse_csv(source, width, height)
    if not BINARY.is_file():
        raise RuntimeError("Build the native analyzer with python -m waferlens build.")
    header = f"{width} {height} {neighbors} {len(sites)}"
    records = [f"{x} {y} {failed}" for (x, y), failed in sites.items()]
    try:
        result = subprocess.run(
            [str(BINARY)], input="\n".join([header, *records]) + "\n",
            capture_output=True, text=True, encoding="utf-8", check=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("The native analyzer did not complete. Rebuild it and try again.") from exc
    return {
        **json.loads(result.stdout),
        "width": width,
        "height": height,
        "neighbors": neighbors,
        "measured": [y * width + x for x, y in sites],
    }


def sample(profile):
    try:
        title, description = SAMPLES[profile]
    except (KeyError, TypeError) as exc:
        raise ValueError("Choose a known sample.") from exc
    size = 29
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(HEADER)
    for y in range(size):
        for x in range(size):
            dx, dy = x - 14, y - 14
            radial = dx * dx + dy * dy
            if radial > 14 * 14:
                continue
            if profile == "edge":
                fail = radial >= 12 * 12 and dy < 0 and dx >= 1 or (x, y) in {(9, 13), (20, 17), (16, 22)}
            elif profile == "center":
                fail = (dx - 1) ** 2 + (dy + 1) ** 2 <= 16 or (x, y) in {(6, 16), (23, 21)}
            else:
                fail = x == y and 8 <= x <= 19
            writer.writerow((x, y, "fail" if fail else "pass"))
    return {"width": size, "height": size, "title": title, "description": description, "csv": output.getvalue()}
