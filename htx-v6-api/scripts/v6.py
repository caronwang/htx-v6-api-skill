"""Offline HTX V6 reference and preflight. No network or credential inputs."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = json.loads((HERE.parent / "references/v6.json").read_text(encoding="utf-8"))
ITEMS = DB["endpoints"]


def find(query, kind=None):
    q = query.strip().casefold()
    candidates = [row for row in ITEMS if not kind or row["kind"] == kind]

    def names(row):
        return [
            v.casefold()
            for v in (
                row["key"],
                row["path"],
                row["ws_path"],
                row["name_zh"],
                row["ws_op"],
                *row["channels"],
            )
            if v
        ]

    exact = [row for row in candidates if q in names(row)]
    return exact or [row for row in candidates if any(q in n for n in names(row))]


def compact(row):
    return [
        row["key"],
        row["name_zh"],
        row["http_method"] or row["kind"],
        row["path"] or row["ws_path"],
        row["demo_status"],
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "query", help="SDK key, REST path, WS channel, Chinese keyword, or code"
    )
    p.add_argument("--kind", choices=["rest", "ws_subscribe", "ws_trade"])
    p.add_argument("--fields", help="Comma-separated parameter NAMES only, no values")
    args = p.parse_args()
    q = args.query.strip()
    out = {"snapshot": DB["snapshot"], "source": DB["source"]}
    if not q:
        p.error("请输入查询词")
    if q.lstrip("-").isdigit():
        if args.fields is not None or args.kind:
            p.error("错误码不能与接口筛选项组合")
        if q not in DB["codes"]:
            p.error("快照未收录该码，请检查是否为 HTTP 状态或新错误码")
        http, zh, en = DB["codes"][q]
        out.update(code=q, http_in_docs=http, zh=zh, en=en)
    else:
        rows = find(q, args.kind)
        if not rows:
            p.error("快照未匹配，请缩短关键词或查官方文档")
        if len(rows) > 1:
            if args.fields is not None:
                p.error("存在多个匹配项，请先用唯一 SDK key 定位接口")
            out.update(matches=[compact(row) for row in rows])
        else:
            row = rows[0]
            out.update(endpoint=row)
            if args.fields is not None:
                names = {v.strip() for v in args.fields.split(",") if v.strip()}
                if any(not v.isascii() or not v.isidentifier() for v in names):
                    p.error("仅输入英文参数名，不接受参数值")
                params = row["rest_params"] or row["ws_args"]
                required = {f["name"] for f in params if f.get("required") is True}
                known = {f["name"] for f in params}
                out["preflight"] = {
                    "missing_required": sorted(required - names),
                    "unlisted": sorted(names - known),
                    "scope": "只检查单条顶层参数名。请另核对条件必填、值域、嵌套字段和数组结构。",
                }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
