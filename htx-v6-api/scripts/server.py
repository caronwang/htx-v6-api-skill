"""HTX V6 read-only stdio MCP. Python 3.9+, no external packages."""
import http.client
import json
import re
import sys
import threading
import time
from urllib.parse import urlencode

HOSTS = {"testnet": "testnet-api.htx.com", "production": "api.htx.com"}
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
BARS = "1m 3m 5m 15m 30m 1H 2H 4H 6H 8H 12H 1D 3D 1W 1M 1Y 6Hutc 12Hutc 1Dutc 3Dutc 1Wutc 1Mutc".split()
SYMBOL = r"^[A-Z0-9]{1,20}-[A-Z0-9]{1,12}(-[A-Z0-9]{1,15})?$"
FAMILY = r"^[A-Z0-9]{1,20}-[A-Z0-9]{1,12}$"
FIELDS = {
    "environment": dict(
        type="string",
        enum=list(HOSTS),
        default="testnet",
        description="模拟盘 testnet（默认）或正式环境公开数据 production。不会自动切换。",
    ),
    "instId": dict(
        type="string", pattern=SYMBOL, description="例如 BTC-USDT 或 BTC-USDT-PERP"
    ),
    "instFamily": dict(type="string", pattern=FAMILY, description="交易品种，例如 BTC-USDT"),
    "instType": dict(type="string", enum=["SPOT", "PERP", "FUTURES"]),
    "bar": dict(type="string", enum=BARS, default="1m"),
    "limit": dict(type="integer", minimum=1, maximum=100, default=20),
    "sz": dict(type="integer", minimum=1, maximum=20, default=5),
}
# endpoint, Chinese description, required and optional fields
ROUTES = {
    "time": ("public/time", "查询 HTX 服务器时间", [], []),
    "instrument": ("public/instruments", "查询单一产品的交易规则与精度", ["instType", "instId"], []),
    "ticker": ("market/ticker", "获取单一产品最新行情", ["instId"], []),
    "books": ("market/books", "查询买卖盘深度，sz 为每侧档数", ["instId"], ["sz"]),
    "candles": (
        "market/candles",
        "查询最近 K 线，保留 HTX 数组和时间戳顺序",
        ["instId"],
        ["bar", "limit"],
    ),
    "trades": ("market/trades", "查询最近市场成交", ["instId"], ["limit"]),
    "funding_rate": ("public/funding-rate", "查询永续合约当前资金费率", ["instId"], []),
    "funding_history": (
        "public/funding-rate-history",
        "查询永续合约历史资金费率",
        ["instId"],
        ["limit"],
    ),
    "open_interest": ("public/open-interest", "查询永续合约市场持仓总量", ["instFamily"], []),
    "mark_price": ("public/mark-price", "查询永续合约标记价格", ["instFamily"], []),
    "price_limit": ("public/price-limit", "查询合约限价", ["instId"], []),
}
PREFIX = "htx_v6_"
INFO = {"name": "htx-v6-public", "version": "1.0.0"}
SAFE = dict(readOnlyHint=True, destructiveHint=False, idempotentHint=True)
TOOLS = [
    dict(
        name=PREFIX + "catalog",
        description="离线查看本服务支持的 HTX V6 路径、参数与环境",
        inputSchema=dict(type="object", properties={}, additionalProperties=False),
        annotations=dict(SAFE, openWorldHint=False),
    )
]
for key, (path, title, required, optional) in ROUTES.items():
    fields = {k: FIELDS[k] for k in required + optional + ["environment"]}
    if key.startswith("funding"):
        fields["instId"] = dict(
            FIELDS["instId"],
            pattern=FAMILY[:-1] + "-PERP$",
            description="永续合约，例如 BTC-USDT-PERP",
        )
    TOOLS.append(
        dict(
            name=PREFIX + key,
            description=title + "。默认模拟盘。GET /api/v6/" + path,
            inputSchema=dict(
                type="object",
                properties=fields,
                required=required,
                additionalProperties=False,
            ),
            annotations=dict(SAFE, openWorldHint=True),
        )
    )
SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}


def validate(name, args):
    if not isinstance(name, str) or name not in SCHEMAS or not isinstance(args, dict):
        raise ValueError("无效工具或参数")
    schema = SCHEMAS[name]
    fields = schema["properties"]
    if args.keys() - fields.keys() or set(schema.get("required", [])) - args.keys():
        raise ValueError("缺少必填参数或包含未支持的参数")
    for k, v in args.items():
        spec = fields[k]
        if spec["type"] == "integer":
            valid = type(v) is int and spec["minimum"] <= v <= spec["maximum"]
        else:
            valid = (
                isinstance(v, str)
                and len(v) <= 64
                and ("enum" not in spec or v in spec["enum"])
                and ("pattern" not in spec or re.fullmatch(spec["pattern"], v))
            )
        if not valid:
            raise ValueError("参数超出允许范围 " + k)
    return {k: args.get(k, spec.get("default")) for k, spec in fields.items()}


class UpstreamError(Exception):
    pass


lock = threading.Lock()
next_request = 0.0


def request(host, path):
    global next_request
    with lock:
        now = time.monotonic()
        if now < next_request:
            raise UpstreamError("本服务限频，请稍后重试")
        next_request = now + 0.25
    conn = http.client.HTTPSConnection(host, timeout=7)
    try:
        conn.request(
            "GET",
            path,
            headers={"Accept": "application/json", "User-Agent": "HTX-V6-MCP/1.0"},
        )
        response = conn.getresponse()
        if response.status != 200:
            if response.status == 429:
                raise UpstreamError("HTX HTTP 429 限频，请稍后重试")
            raise UpstreamError("HTX HTTP %d" % response.status)
        data = response.read(524289)
        if len(data) > 524288:
            raise UpstreamError("响应过大，请缩小查询范围")
        obj = json.loads(data, parse_float=str)
        if (
            not isinstance(obj, dict)
            or str(obj.get("code")) != "0"
            or "data" not in obj
        ):
            code = str(obj.get("code")) if isinstance(obj, dict) else ""
            raise UpstreamError(
                "HTX 业务异常 " + (code if re.fullmatch(r"-?\d{1,12}", code) else "未知")
            )
        return obj["data"]
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
        raise UpstreamError("无法获取 HTX 响应，请检查网络或稍后重试") from exc
    finally:
        conn.close()


def call(name, args):
    query = validate(name, args)
    key = name[len(PREFIX) :]
    if key == "catalog":
        return {
            "hosts": HOSTS,
            "default": "testnet",
            "scope": "public GET only",
            "tools": [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "params": list(t["inputSchema"]["properties"]),
                }
                for t in TOOLS[1:]
            ],
        }
    env = query.pop("environment")
    if key in ("open_interest", "mark_price"):
        query["instType"] = "PERP"
    path = "/api/v6/" + ROUTES[key][0]
    url = path + ("?" + urlencode(query) if query else "")
    data = request(HOSTS[env], url)
    return dict(environment=env, url="https://" + HOSTS[env] + url, data=data)


def error(i, code, msg):
    return {"jsonrpc": "2.0", "id": i, "error": {"code": code, "message": msg}}


def rpc(raw):
    try:
        m = json.loads(raw)
    except (ValueError, RecursionError):
        return error(None, -32700, "Parse error")
    if not isinstance(m, dict) or m.get("jsonrpc") != "2.0":
        return error(None, -32600, "Invalid Request")
    if "id" not in m:
        return (
            None
            if isinstance(m.get("method"), str)
            else error(None, -32600, "Invalid Request")
        )
    i = m["id"]
    method = m.get("method")
    p = m.get("params", {})
    if type(i) not in (int, str) or not isinstance(method, str):
        return error(None, -32600, "Invalid Request")
    if not isinstance(p, dict):
        return error(i, -32602, "Invalid params")
    if method == "initialize":
        v = p.get("protocolVersion")
        result = dict(
            protocolVersion=v if v in VERSIONS else VERSIONS[0],
            capabilities={"tools": {"listChanged": False}},
            serverInfo=INFO,
            instructions="仅查询 HTX 公开数据。请标明环境，模拟盘数据不能当作正式行情。",
        )
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            output = call(p.get("name"), p.get("arguments", {}))
            result = dict(
                content=[
                    dict(type="text", text=json.dumps(output, ensure_ascii=False))
                ],
                isError=False,
            )
        except ValueError as exc:
            return error(i, -32602, str(exc))
        except UpstreamError as exc:
            result = dict(content=[dict(type="text", text=str(exc))], isError=True)
    else:
        return error(i, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": i, "result": result}


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        result = rpc(line)
        if result is not None:
            sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()
