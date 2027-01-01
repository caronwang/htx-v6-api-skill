"""Call the bundled HTX V6 public MCP over stdio. Network requires --fetch."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

SERVER = Path(__file__).resolve().with_name("server.py")
PINS = {
    "server.py": "e027ca55c021b65c0e9c35480b20daf00119e15a644ff94c33faad6f761bb2b2",
    "gateway.py": "367272b175ec1930eb84e2f35b744c616488a106cc26e1e5c6e342f91bf6c451",
    "transport.py": "0d409f2d000f6c69f36d579ce0aa5e959edeb6f24bdd29530db525c02dba8818",
    "endpoints.json": "971660468bfcc5d1ec2dfc7a1c5785c09d91d20d449da96e10869dba1eb44cc8",
}
TOOLS = "catalog time instrument ticker books candles trades funding_rate funding_history open_interest mark_price price_limit".split()


def check_sources():
    for name, pin in PINS.items():
        file = SERVER.with_name(name)
        if (
            file.is_symlink()
            or not file.is_file()
            or hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            != pin
        ):
            raise SystemExit("MCP 2.0.0 文件不匹配，请恢复完整目录。未执行请求。")


def run(name, args):
    check_sources()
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
        if (
            init["result"]["serverInfo"] != {"name": "htx-v6", "version": "2.0.0"}
            or reply["id"] != 2
        ):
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
