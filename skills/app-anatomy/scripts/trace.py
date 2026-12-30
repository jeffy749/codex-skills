#!/usr/bin/env python3
"""Check a small user-visible interaction model. No browser or network calls."""
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 512 * 1024


def obj(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"重复字段：{key[:50]}")
        out[key] = value
    return out


def fields(x, keys):
    if not isinstance(x, dict) or set(x) != set(keys.split()):
        raise ValueError("对象应包含且仅包含：" + keys)


def text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"必须为 1–{limit} 字的非空文本")
    value.encode("utf-8")
    return value


def load(file):
    if file == "-":
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        file = Path(file)
        if file.is_symlink() or not file.is_file():
            raise ValueError("请指定本地普通 JSON 文件")
        with file.open("rb") as f:
            data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("模型超过 512 KiB，请只选一条流程")
    m = json.loads(data.decode("utf-8-sig"), object_pairs_hook=obj)
    fields(m, "title states edges start goals")
    text(m["title"], 100)
    states = m["states"]
    if not isinstance(states, dict) or not 1 <= len(states) <= 120:
        raise ValueError("需要 1–120 个状态")
    for key, state in states.items():
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", key):
            raise ValueError("状态 ID 须以英文字母开头，只用字母、数字、横线或下划线，最多 48 字符")
        fields(state, "name detail")
        text(state["name"], 60)
        text(state["detail"], 500)
    goals = m["goals"]
    if (text(m["start"], 48) not in states or not isinstance(goals, list) or not goals
            or any(text(g, 48) not in states for g in goals)):
        raise ValueError("起点和非空的目标列表必须引用已定义的状态")
    if len(goals) != len(set(goals)):
        raise ValueError("目标 ID 应唯一")
    if not isinstance(m["edges"], list) or len(m["edges"]) > 400:
        raise ValueError("edges 必须是最多 400 条边的数组")
    used = set()
    for e in m["edges"]:
        fields(e, "from action to kind evidence")
        if any(text(e[k], 48) not in states for k in ("from", "to")):
            raise ValueError("动作引用了未知状态")
        if e["kind"] not in ("观察", "推断", "提案"):
            raise ValueError("kind 应为观察、推断或提案")
        text(e["evidence"], 500)
        k = (e["from"], text(e["action"], 90).strip())
        if k in used:
            raise ValueError("相同起点的动作应唯一，条件分支请在动作名中标明")
        used.add(k)
    return m


def check(m, edges):
    forward, backward = defaultdict(list), defaultdict(list)
    for edge in edges:
        forward[edge["from"]].append(edge)
        backward[edge["to"]].append(edge["from"])
    start = m["start"]
    paths, todo = {start: []}, deque([start])
    while todo:
        here = todo.popleft()
        for e in forward[here]:
            there = e["to"]
            if there not in paths:
                paths[there] = paths[here] + [e["action"]]
                todo.append(there)
    can_win = set(m["goals"])
    todo = deque(can_win)
    while todo:
        for prev in backward[todo.popleft()]:
            if prev not in can_win:
                can_win.add(prev)
                todo.append(prev)
    best = min((paths[g] for g in m["goals"] if g in paths), key=len, default=None)
    return {"shortest_actions": best, "unreachable": sorted(m["states"].keys() - paths.keys()),
            "no_route_to_goal": sorted(paths.keys() - can_win), "edge_count": len(edges)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="UTF-8 JSON 文件，或用 - 从标准输入读取")
    parser.add_argument("--html", type=Path, help="生成新的离线推演页")
    args = parser.parse_args()
    try:
        model = load(args.model)
        result = {"observed": check(model, [e for e in model["edges"] if e["kind"] == "观察"]),
                  "full": check(model, model["edges"])}
        if args.html:
            if args.html.suffix.lower() != ".html":
                raise ValueError("输出文件应为 .html")
            template = Path(__file__).resolve().parents[1] / "assets" / "explorer.html"
            page = template.read_text(encoding="utf-8")
            blob = json.dumps(dict(model=model, report=result), ensure_ascii=False)
            blob = blob.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
            if page.count("__FLOW_DATA__") != 1:
                raise ValueError("缺少匹配的页面模板")
            with args.html.open("x", encoding="utf-8") as file:
                file.write(page.replace("__FLOW_DATA__", blob))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RecursionError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
