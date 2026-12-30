#!/usr/bin/env python3
"""Local-only taste ledger and portable blind comparisons. Python 3.9+."""
import argparse
import base64
import collections
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("TASTE_EYE_HOME") or
          (Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "taste-eye-data")) / "taste.sqlite3"
KEYS = ("scope", "axis", "case", "value", "reason")
SCHEMA = """CREATE TABLE IF NOT EXISTS votes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, axis TEXT NOT NULL,
 sample TEXT NOT NULL, value TEXT NOT NULL, reason TEXT NOT NULL, kind TEXT NOT NULL,
 at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(scope,axis,sample))"""
COLUMNS = 'SELECT id,scope,axis,sample AS "case",value,reason,kind,at FROM votes'


def clean(text, key):
    limit = 500 if key == "reason" else 100
    if not isinstance(text, str) or not (int(key != 'reason') <= len(text.strip()) <= limit):
        raise ValueError(f"{key} 须为有效文本，上限 {limit} 字")
    t = text.strip()
    if any(ord(c) < 32 for c in t):
        raise ValueError(f"{key} 请使用单行文本")
    return t


def validate(record):
    if not isinstance(record, dict) or set(record) != set(KEYS):
        raise ValueError("每条记录仅含 scope / axis / case / value / reason")
    return tuple(clean(record[k], k) for k in KEYS)


def local_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("请指定本地普通文件，不使用符号链接")
    return path


def read_data(path):
    if path == "-":
        raw = sys.stdin.read(100001)
    else:
        with local_file(Path(path)).open(encoding="utf-8-sig") as src:
            raw = src.read(100001)
    if len(raw) > 100000:
        raise ValueError("导入内容过长")
    doc = json.loads(raw)
    if (not isinstance(doc, dict) or set(doc) != {"format", "choices"} or
            doc.get("format") != "taste-eye/1" or not isinstance(doc["choices"], list) or
            len(doc["choices"]) > 100):
        raise ValueError("需要 taste-eye/1 格式，至多 100 条")
    records = [validate(d) for d in doc["choices"]]
    if len({r[:3] for r in records}) != len(records):
        raise ValueError("同一场景、维度、案例重复")
    return records


def write(records, kind, replace):
    if not records:
        return {"新建": [], "未变": [], "替换": []}
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB))
    try:
        result = {"新建": [], "未变": [], "替换": []}
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(SCHEMA)
            for record in records:
                row = conn.execute("SELECT id,value,reason,kind FROM votes WHERE scope=? AND axis=? AND sample=?", record[:3]).fetchone()
                if row and row[1:] == record[3:] + (kind,):
                    result["未变"].append(row[0])
                    continue
                if row:
                    if not replace or row[3] != kind:
                        raise ValueError(f"与 #{row[0]} 冲突，整批未写入。仅同类记录可用 --replace 修正。")
                    conn.execute("DELETE FROM votes WHERE id=?", (row[0],))
                ident = conn.execute("INSERT INTO votes(scope,axis,sample,value,reason,kind) VALUES (?,?,?,?,?,?)",
                                     record + (kind,)).lastrowid
                result["替换" if row else "新建"].append(ident)
        return result
    finally:
        conn.close()


def query(args):
    if not DB.exists():
        if args.action == "forget":
            raise ValueError("没有这条记录")
        return []
    rw = args.action == "forget"
    uri = DB.resolve().as_uri() + ("?mode=rw" if rw else "?mode=ro")
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if rw:
            with conn:
                if not conn.execute("DELETE FROM votes WHERE id=?", (args.id,)).rowcount:
                    raise ValueError("没有这条记录")
            return {"已删除ID": args.id}
        clause, params = "", ()
        if args.scope:
            clause, params = " WHERE scope=?", (args.scope,)
            if args.action == "profile":
                clause, params = " WHERE scope IN (?,?)", (args.scope, "通用")
        rows = [dict(r) for r in conn.execute(COLUMNS + clause + " ORDER BY id DESC", params)]
    finally:
        conn.close()
    if args.action == "list":
        return rows
    groups = collections.defaultdict(list)
    for row in rows:
        groups[(row["scope"], row["axis"])].append(row)
    result = []
    for (scope, axis), hits in sorted(groups.items()):
        rules = [h for h in hits if h["kind"] == "rule"]
        votes = collections.Counter(h["value"] for h in hits if h["kind"] == "choice")
        status, value = "单例", None
        if rules:
            status, value = "明示", rules[0]["value"]
        elif len(votes) > 1:
            status = "有分歧"
        elif sum(votes.values()) >= 2:
            status, value = "复现", hits[0]["value"]
        result.append(dict(scope=scope, axis=axis, status=status, suggestion=value,
                           counts=dict(votes), latest_rule_id=rules[0]["id"] if rules else None,
                           evidence=[h["id"] for h in hits]))
    return result


def pack_image(path):
    with local_file(Path(path)).open("rb") as src:
        data = src.read(12*1024*1024+1)
    if len(data) > 12*1024*1024:
        raise ValueError("单张图片限 12 MiB")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError("仅支持本地 PNG、JPEG 或 WebP")
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")


def pair(a):
    title = clean(a.case, "case")
    values = [clean(x, "value") for x in (a.a, a.b)]
    images = [pack_image(p) for p in (a.first, a.second)]
    if values[0] == values[1] or images[0] == images[1]:
        raise ValueError("两种处理与图片均应有区别")
    data = [dict(scope=clean(a.scope, "scope"), axis=clean(a.axis, "axis"),
                 case=title, values=values, images=images)]
    template = (ROOT / "assets" / "taste-lab.html").read_text(encoding="utf-8")
    mark = '<script id="rounds" type="application/json">'
    start = template.index(mark) + len(mark)
    end = template.index('</script>', start)
    content = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    page = template[:start] + content + template[end:]
    out = Path(a.out)
    if out.suffix.lower() != ".html":
        raise ValueError("目标文件应为 .html")
    with out.open("x", encoding="utf-8") as dst:
        dst.write(page)
    return {"盲选页": str(out.resolve()), "提示": "内嵌原图，只在本地比较。先验证两图正常显示、只改变所测因素。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sp = parser.add_subparsers(dest="action", required=True)
    for name in ("profile", "list"):
        sp.add_parser(name).add_argument("--scope")
    sp.add_parser("forget").add_argument("id", type=int)
    note = sp.add_parser("note")
    for field in KEYS:
        note.add_argument("--"+field, required=field != "reason", default="")
    note.add_argument("--kind", choices=("choice", "rule"), default="choice")
    note.add_argument("--replace", action="store_true")
    imp = sp.add_parser("import")
    imp.add_argument("file", help="JSON file, or - for stdin; preview by default")
    imp.add_argument("--save", action="store_true")
    imp.add_argument("--replace", action="store_true")
    ab = sp.add_parser("pair")
    ab.add_argument("first")
    ab.add_argument("second")
    for field in ("scope", "axis", "case", "a", "b", "out"):
        ab.add_argument("--"+field, required=True)
    a = parser.parse_args()
    if a.action == "pair":
        result = pair(a)
    elif a.action == "import":
        records = read_data(a.file)
        result = write(records, "choice", a.replace) if a.save else {"预览（未写入）": [dict(zip(KEYS, r)) for r in records]}
    elif a.action == "note":
        result = write([validate({k: getattr(a, k) for k in KEYS})], a.kind, a.replace)
    else:
        result = query(a)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as err:
        print("taste-eye:", err, file=sys.stderr)
        sys.exit(1)
