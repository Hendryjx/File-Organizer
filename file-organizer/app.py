import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, render_template, request
import humanize

app = Flask(__name__)

CATEGORIES = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".ico", ".tiff"},
    "Videos": {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods"},
    "Presentations": {".ppt", ".pptx", ".odp"},
    "Code": {
        ".py", ".js", ".ts", ".html", ".css", ".java", ".cpp", ".c", ".go", ".rs",
        ".rb", ".php", ".sh", ".bat", ".json", ".yaml", ".yml", ".xml", ".toml",
        ".ini", ".cfg", ".md",
    },
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Executables": {".exe", ".msi", ".dmg", ".app", ".deb", ".rpm"},
    "Fonts": {".ttf", ".otf", ".woff", ".woff2"},
}

EXT_TO_CATEGORY = {}
for cat, exts in CATEGORIES.items():
    for ext in exts:
        EXT_TO_CATEGORY[ext] = cat

DATE_PATTERN = re.compile(r"^(\d{4})-(\d{2})-\d{2}")


def get_sub_theme(filename: str) -> str | None:
    lower = filename.lower()
    if lower.startswith(("screenshot", "screen shot")):
        return "Screenshots"
    if lower.startswith(("invoice", "receipt")):
        return "Financial"
    if lower.startswith(("img_", "dsc_", "dcim")):
        return "Camera Photos"
    if lower.startswith(("backup", "copy")):
        return "Backups"
    m = DATE_PATTERN.match(filename)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return None


def scan_folder(folder: str) -> dict:
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        return {"error": f"Not a valid directory: {folder}"}

    categories: dict[str, dict] = {}
    total_files = 0
    total_size = 0

    for root, _, files in os.walk(folder):
        for fname in files:
            fpath = os.path.join(root, fname)
            try:
                stat = os.stat(fpath)
            except OSError:
                continue

            ext = os.path.splitext(fname)[1].lower()
            cat = EXT_TO_CATEGORY.get(ext, "Other")
            sub = get_sub_theme(fname) or "General"

            if cat not in categories:
                categories[cat] = {"sub_themes": {}, "count": 0, "total_size": 0}

            bucket = categories[cat]
            bucket["count"] += 1
            bucket["total_size"] += stat.st_size

            if sub not in bucket["sub_themes"]:
                bucket["sub_themes"][sub] = []

            bucket["sub_themes"][sub].append({
                "name": fname,
                "path": fpath,
                "size": stat.st_size,
                "size_human": humanize.naturalsize(stat.st_size, binary=True),
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            })

            total_files += 1
            total_size += stat.st_size

    for cat in categories.values():
        cat["total_size_human"] = humanize.naturalsize(cat["total_size"], binary=True)

    return {
        "categories": categories,
        "total_files": total_files,
        "total_size_human": humanize.naturalsize(total_size, binary=True),
    }


def suggest_moves(folder: str) -> list[dict]:
    data = scan_folder(folder)
    if "error" in data:
        return data

    organized_root = os.path.join(os.path.abspath(folder), "Organized")
    moves = []

    for cat_name, cat_data in data["categories"].items():
        for sub_name, files in cat_data["sub_themes"].items():
            dest_dir = os.path.join(organized_root, cat_name)
            if sub_name != "General":
                dest_dir = os.path.join(dest_dir, sub_name)
            for f in files:
                if organized_root in f["path"]:
                    continue
                moves.append({
                    "src": f["path"],
                    "dest": os.path.join(dest_dir, f["name"]),
                })

    return {"moves": moves, "organized_root": organized_root}


def safe_dest(dest: str) -> str:
    if not os.path.exists(dest):
        return dest
    base, ext = os.path.splitext(dest)
    counter = 1
    while True:
        candidate = f"{base}_{counter}{ext}"
        if not os.path.exists(candidate):
            return candidate
        counter += 1


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/scan", methods=["POST"])
def api_scan():
    path = request.json.get("path", "")
    return jsonify(scan_folder(path))


@app.route("/api/suggest", methods=["POST"])
def api_suggest():
    path = request.json.get("path", "")
    return jsonify(suggest_moves(path))


@app.route("/api/move", methods=["POST"])
def api_move():
    moves = request.json.get("moves", [])
    results = []
    for m in moves:
        src, dest = m["src"], m["dest"]
        if not os.path.exists(src):
            results.append({"src": src, "status": "error", "message": "Source not found"})
            continue
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            final_dest = safe_dest(dest)
            shutil.move(src, final_dest)
            results.append({"src": src, "dest": final_dest, "status": "ok"})
        except Exception as e:
            results.append({"src": src, "status": "error", "message": str(e)})

    ok = sum(1 for r in results if r["status"] == "ok")
    return jsonify({"results": results, "moved": ok, "errors": len(results) - ok})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
