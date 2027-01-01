"""Call the bundled HTX V6 public MCP over stdio. Network requires --fetch."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

SERVER = Path(__file__).resolve().with_name("server.py")
PIN = "7228ee5841b64c4fde028d5ec6ffca8f1b9cb3e5d2bc6e1bc3adadde58a20d1a"
TOOLS = "catalog time instrument ticker books candles trades funding_rate funding_history open_interest mark_price price_limit".split()


def run(name, args):
    try:
        source = SERVER.read_bytes().replace(b"\r\n", b"\n")
    except OSError:
        raise SystemExit("无法读取内置 scripts/server.py，请完整安装 htx-v6-api 目录。")
    if SERVER.is_symlink() or hashlib.sha256(source).hexdigest() != PIN:
        raise SystemExit("内置 MCP 校验失败，请恢复同一版本的 public.py 和 server.py。未执行请求。")
    frames = [
        dict(
            id=1,
            method="initialize",
            params=dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="v6-reader", version="1"),
            ),
        ),
        dict(method="notifications/initialized"),
        dict(
            id=2,
            method="tools/call",
            params=dict(name="htx_v6_" + name, arguments=args),
        ),
    ]
    payload = "".join(json.dumps(dict(jsonrpc="2.0", **item)) + "\n" for item in frames)
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(SERVER)],
            input=payload,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=True,
        )
        init, reply = [json.loads(line) for line in proc.stdout.splitlines()]
        if init["result"]["serverInfo"]["name"] != "htx-v6-public" or reply["id"] != 2:
            raise SystemExit("MCP 返回身份或请求 ID 不匹配")
        if "error" in reply:
            raise SystemExit(reply["error"]["message"])
        result = reply["result"]
        text = result["content"][0]["text"]
        if result.get("isError"):
            raise SystemExit(text)
        obj = json.loads(text)
        if name != "catalog" and obj["environment"] != args["environment"]:
            raise SystemExit("响应环境不一致")
        return obj
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
    ):
        raise SystemExit("本地 MCP 响应不可用，请检查项目版本和连接")


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("name", choices=TOOLS)
    p.add_argument("--instId")
    p.add_argument("--instFamily")
    p.add_argument("--instType", choices=["SPOT", "PERP", "FUTURES"])
    p.add_argument("--bar")
    p.add_argument("--limit", type=int)
    p.add_argument("--sz", type=int)
    p.add_argument(
        "--environment", choices=["testnet", "production"], default="testnet"
    )
    p.add_argument("--fetch", action="store_true")
    options = vars(p.parse_args())
    name = options.pop("name")
    fetch = options.pop("fetch")
    args = {k: v for k, v in options.items() if v is not None}
    if name == "catalog":
        args.pop("environment")
    elif not fetch:
        p.error("网络查询需要 --fetch。离线接口检索请使用 v6.py")
    print(json.dumps(run(name, args), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
