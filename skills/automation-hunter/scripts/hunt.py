#!/usr/bin/env python3
"""Read one UTF-8 task log and estimate net minutes for each repeated task."""
import argparse
import csv
import io
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

FIELDS = ["任务", "次数", "手动分钟", "剩余分钟", "搭建分钟", "每周维护分钟"]
MAX_BYTES = 2 * 1024**2


def positive(value):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise ValueError("须为正整数（最多 9 位）")
    return int(value)


def parse_minutes(value, field):
    if not value:
        return None
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,3})?", value):
        raise ValueError(f"{field}须为非负数（整数最多 9 位，小数最多 3 位）或留空")
    return Fraction(value)


def load(path):
    if path == "-":
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        path = Path(path)
        if path.is_symlink() or not path.is_file():
            raise ValueError("请指定普通 CSV 文件")
        with path.open("rb") as src:
            data = src.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("请指定不超过 2 MiB 的普通 CSV 文件")
    records = {}
    with io.StringIO(data.decode("utf-8-sig"), newline="") as src:
        reader = csv.reader(src, strict=True)
        if next(reader, None) != FIELDS:
            raise ValueError("表头应为：" + ",".join(FIELDS))
        for row in reader:
            if not row:
                continue
            try:
                if len(row) != len(FIELDS):
                    raise ValueError("列数不符")
                name, count, manual, residual, setup, upkeep = (v.strip() for v in row)
                if not name or len(name) > 160 or not name.isprintable():
                    raise ValueError("任务名应为 1–160 个可打印字符")
                n = positive(count)
                item = records.setdefault(name, {"count": 0, "saved": 0, "missing": set(), "cost": {}})
                item["count"] += n
                for field, raw in zip(FIELDS[2:4], (manual, residual)):
                    minutes = parse_minutes(raw, field)
                    if minutes is None:
                        item["missing"].add(field)
                    else:
                        item["saved"] += n * minutes * (1 if field == "手动分钟" else -1)
                for field, raw in zip(FIELDS[4:], (setup, upkeep)):
                    minutes = parse_minutes(raw, field)
                    if minutes is not None and item["cost"].setdefault(field, minutes) != minutes:
                        raise ValueError(f"同一任务的{field}不一致，方案不同请分开命名")
            except ValueError as err:
                raise ValueError(f"第 {reader.line_num} 行：{err}") from err
    if not records:
        raise ValueError("缺少任务记录")
    return records


def estimate(records, days, weeks):
    results = []
    for name, item in records.items():
        missing = item["missing"] | (set(FIELDS[4:]) - item["cost"].keys())
        out = {"任务": name, "次数": item["count"], "待补测": [key for key in FIELDS if key in missing]}
        if not missing:
            setup, upkeep = (item["cost"][f] for f in FIELDS[4:])
            weekly = item["saved"] * 7 / days - upkeep
            net = weekly * weeks - setup
            out.update(每周净省分钟=round(float(weekly), 3),
                       周期净省分钟=round(float(net), 3),
                       回本整周=math.ceil(setup / weekly) if weekly > 0 else None)
        if item["count"] < 2:
            status = "仅一次，先观察"
        elif missing:
            status = "待补测"
        elif net > 0:
            status = "试做候选"
        else:
            status = "周期内无净节省"
        out["按时间初筛"] = status
        results.append(out)
    results.sort(key=lambda x: (x["按时间初筛"] != "试做候选", -x.get("周期净省分钟", -math.inf)))
    return {"观察天数": days, "预测周数": weeks, "假设": "频率、耗时和维护量不变；仅计人工时间，不代表实际收益或执行许可。", "任务": results}


def main():
    parser = argparse.ArgumentParser(description="按同名任务汇总，估算扣除复核、维护和搭建时间后的净节省。")
    parser.add_argument("file", help="UTF-8 CSV 文件，或用 - 从标准输入读取")
    parser.add_argument("--days", type=positive, required=True, help="观察的完整自然日数，含未发生任务的日期")
    parser.add_argument("--weeks", type=positive, default=4, help="预测的周数（默认 4）")
    args = parser.parse_args()
    try:
        report = estimate(load(args.file), args.days, args.weeks)
    except (OSError, ValueError, csv.Error) as err:
        parser.error(str(err))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
