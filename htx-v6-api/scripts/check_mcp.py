"""Offline integration check and preview of the bundled HTX V6 stdio process."""
import json
from pathlib import Path
import subprocess
import sys

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from public import SERVER, check_sources


def require(ok, reason):
    if not ok:
        raise SystemExit("检查失败 " + reason)


def exchange(calls):
    frames = [
        dict(
            jsonrpc="2.0",
            method="initialize",
            id=1,
            params=dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="htx-check", version="2"),
            ),
        ),
        dict(jsonrpc="2.0", method="notifications/initialized"),
    ]
    frames.extend(
        dict(jsonrpc="2.0", method=method, params=params, id=i)
        for i, (method, params) in enumerate(calls, 2)
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(SERVER)],
        input="".join(json.dumps(f) + "\n" for f in frames),
        encoding="utf-8",
        env={},
        capture_output=True,
        timeout=20,
        check=True,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    require(
        [r.get("id") for r in replies] == list(range(1, len(calls) + 2)), "MCP 响应 ID"
    )
    for r in replies:
        if "error" in r:
            raise SystemExit(r["error"]["message"])
        require(not r["result"].get("isError"), "工具返回错误")
    require(
        replies[0]["result"]["serverInfo"] == {"name": "htx-v6", "version": "2.0.0"},
        "服务版本",
    )
    return [r["result"] for r in replies[1:]]


def call(name, args):
    return ("tools/call", dict(name=name, arguments=args))


def unpack(result):
    return json.loads(result["content"][0]["text"])


def main():
    check_sources()
    index = json.loads(SERVER.with_name("endpoints.json").read_text(encoding="utf-8"))
    names = {
        e["key"]: "htx_v6_" + e["key"].replace(".", "_") for e in index["endpoints"]
    }
    if len(sys.argv) != 1:
        require(len(sys.argv) == 3 and sys.argv[1] in names, "使用 接口键名 和 JSON 参数")
        args = dict(
            params=json.loads(sys.argv[2]), execute=False, environment="testnet"
        )
        value = unpack(exchange([call(names[sys.argv[1]], args)])[0])
        require(value.get("sent") is False and value["mode"] == "preview", "非预览结果")
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return
    order = dict(
        instId="BTC-USDT",
        tdMode="cross",
        side="buy",
        ordType="limit",
        px="60000",
        sz="0.001",
    )
    results = exchange(
        [
            ("tools/list", {}),
            call("htx_v6_catalog", {}),
            call(names["trade.place_order"], dict(params=order)),
            call(names["ws.trade.place_order"], dict(params=order)),
        ]
    )
    tools = {t["name"]: t for t in results[0]["tools"]}
    catalog, rest, ws = map(unpack, results[1:])
    require(
        len(tools) == 131 and len(names) == 119 and len(catalog["aliases"]) == 11,
        "工具总数",
    )
    require(
        {x["name"] for x in catalog["tools"]} == set(names.values()) <= tools.keys(),
        "接口映射",
    )
    require(catalog["default"] == "testnet", "默认环境")
    for data in (rest, ws):
        require(
            data["mode"] == "preview"
            and data["sent"] is False
            and data["enabled"] is False
            and data["request"]["environment"] == "testnet"
            and "confirmation" not in data,
            "写权限",
        )
    require(
        rest["request"]["path"] == "/api/v6/trade/order"
        and rest["request"]["body"] == order,
        "REST",
    )
    require(ws["request"]["frame"] == dict(op="place-order", args=[order]), "WS")
    print(
        json.dumps(
            dict(
                server=str(SERVER),
                version="2.0.0",
                tools=len(tools),
                endpoints=len(names),
                restPreview="OK",
                wsPreview="OK",
                privateEnabled=False,
                sent=False,
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
