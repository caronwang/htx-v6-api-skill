"""HTX UTA V6 fixed-route MCP tools. Only the local stdio entry point can grant access."""
import json
import re
import secrets
import time
from pathlib import Path
from decimal import Decimal
import transport

INDEX = json.loads(
    Path(__file__).with_name("endpoints.json").read_text(encoding="utf-8")
)
ENDPOINTS = {e["key"]: e for e in INDEX["endpoints"]}
NAMES = {"htx_v6_" + k.replace(".", "_"): e for k, e in ENDPOINTS.items()}
if len(NAMES) != len(INDEX["endpoints"]):
    raise RuntimeError("Duplicate HTX route")
HOSTS = {"testnet": "testnet-api.htx.com", "production": "api.htx.com"}
ALLOW = frozenset()
PENDING = {}
TYPES = {
    "String": "string",
    "Boolean": "boolean",
    "List<String>": "array",
    "List<Object>": "array",
    "Object": "object",
}


def writing(e):
    return e["kind"] == "ws_trade" or (
        e["kind"] == "rest" and e["http_method"] != "GET"
    )


def batch(e):
    return e["body_type"] == "array" or (e["ws_op"] or "").startswith("batch-")


def obj(fields, required=()):
    return dict(
        type="object",
        properties=fields,
        required=list(required),
        additionalProperties=False,
    )


def parameters(e):
    params = e["rest_params"] or e["ws_args"]
    fields = {}
    required = []
    for p in params:
        key = p["name"]
        if key.startswith(">"):
            continue
        kind = p.get(
            "type", "Boolean" if key in ("reduceOnly", "enableBorrow") else "String"
        )
        spec = dict(type=TYPES[kind], description=p["desc"][:145])
        if kind == "String":
            spec.update(minLength=1, maxLength=1024)
        if key == "accessKey":
            spec.update(
                enum=["@local"], description="固定用 @local 引用本机的目标子账户 Key。不要传真实 Key。"
            )
        if key == "channel":
            spec["enum"] = e["channels"]
        if kind == "List<String>":
            spec["items"] = dict(type="string", minLength=1, maxLength=256)
        if kind in ("List<Object>", "Object"):
            nested = [q for q in params if q["name"].startswith(">")]
            item = obj(
                {
                    q["name"][1:].strip(): dict(
                        type=TYPES[q["type"]], minLength=1, description=q["desc"][:70]
                    )
                    for q in nested
                },
                [q["name"][1:].strip() for q in nested if q["required"]],
            )
            if kind == "Object":
                spec.update(item)
            else:
                spec["items"] = item
        fields[key] = spec
        # The index combines several algorithm-specific parameter tables.
        if p["required"] and not (
            e["key"] == "algo.place_order"
            and key in ("trigPx", "trigOrdPx", "activePx", "bboType")
        ):
            required.append(key)
    schema = obj(fields, required)
    if batch(e):
        schema = dict(
            type="array",
            items=schema,
            minItems=1,
            maxItems=10 if e["module"] == "algo" else 20,
        )
    return schema


def tool(name, e):
    write = writing(e)
    fields = dict(
        environment=dict(type="string", enum=list(HOSTS), default="testnet"),
        params=parameters(e),
        execute=dict(type="boolean", default=False, description="默认离线预览。true 才可联网。"),
    )
    if write:
        fields["confirmation"] = dict(
            type="string", description="同进程预览返回的一次性确认码。须先取得用户对这笔操作的明确授权。"
        )
    if e["kind"] == "ws_subscribe":
        fields.update(
            maxMessages=dict(type="integer", minimum=1, maximum=50, default=1),
            waitSeconds=dict(type="integer", minimum=1, maximum=120, default=10),
        )
    if e["kind"] == "ws_trade":
        fields["requestId"] = dict(type="string", pattern="^[a-zA-Z0-9]{1,32}$")
    desc = (
        e["name_zh"]
        + " · "
        + (e["http_method"] or e["ws_op"])
        + " "
        + (e["path"] or e["ws_path"])
    )
    desc += "。默认模拟盘预览。" + ("写入，须明确授权并二次确认。" if write else "")
    if e["demo_status"] != "supported":
        desc += "模拟盘 " + e["demo_status"]
    return dict(
        name=name,
        description=desc,
        inputSchema=obj(
            fields, ["params"] if fields["params"].get("required") or batch(e) else []
        ),
        annotations=dict(
            readOnlyHint=not write,
            destructiveHint=write,
            idempotentHint=not write,
            openWorldHint=True,
        ),
    )


TOOLS = [tool(n, e) for n, e in NAMES.items()]
SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}


def validate(v, s, loc="arguments"):
    t = s["type"]
    if (
        type(v)
        is not {
            "object": dict,
            "array": list,
            "integer": int,
            "string": str,
            "boolean": bool,
        }[t]
    ):
        raise ValueError(loc + " 需要 " + t)
    if "enum" in s and v not in s["enum"]:
        raise ValueError(loc + " 不在允许范围")
    if t == "object":
        if v.keys() - s["properties"].keys():
            raise ValueError(loc + " 含未知字段")
        for k in s["required"]:
            if k not in v:
                raise ValueError(loc + " 缺少 " + k)
        for k, x in v.items():
            validate(x, s["properties"][k], loc + "." + k)
    elif t == "array":
        if not s.get("minItems", 0) <= len(v) <= s.get("maxItems", 100):
            raise ValueError(loc + " 数组长度越界")
        for i, x in enumerate(v):
            validate(x, s["items"], loc + "[%s]" % i)
    elif t == "integer":
        if not s["minimum"] <= v <= s["maximum"]:
            raise ValueError(loc + " 超出范围")
    elif t == "string":
        if not s.get("minLength", 1) <= len(v) <= s.get("maxLength", 1024) or re.search(
            r"[\x00-\x1f\ud800-\udfff]", v
        ):
            raise ValueError(loc + " 字符串无效")
        if "pattern" in s and not re.fullmatch(s["pattern"], v):
            raise ValueError(loc + " 格式无效")


def conditions(e, p):
    k = e["key"]
    if e["module"] == "trade" and (writing(e) or k == "trade.get_order"):
        if "ordType" in p:
            if (
                p["ordType"]
                not in ("limit", "market", "post_only", "fok", "ioc", "rpi")
                or p["side"] not in ("buy", "sell")
                or p["tdMode"] not in ("cross", "cash", "isolated")
            ):
                raise ValueError("交易方向、订单类型或交易模式无效")
            if p["ordType"] in ("limit", "post_only", "ioc", "fok") and "px" not in p:
                raise ValueError("缺少 px")
            if p["ordType"] == "market" and "px" in p:
                raise ValueError("市价单请勿传 px")
        if (
            any(
                x in k
                for x in (
                    "amend",
                    "cancel_order",
                    "cancel_batch",
                    "batch_cancel",
                    "get_order",
                )
            )
            and k != "trade.cancel_orders_by_inst"
        ):
            if not ("ordId" in p or "clOrdId" in p):
                raise ValueError("需提供 ordId 或 clOrdId")
        if "amend" in k and not ("newPx" in p or "newSz" in p):
            raise ValueError("需提供 newPx 或 newSz")
        for field in ("clOrdId", "reqId", "tag"):
            if field in p and not re.fullmatch(
                "[A-Za-z0-9]{1,%d}" % (16 if field == "tag" else 32), p[field]
            ):
                raise ValueError(field + " 格式无效")
    if k == "trade.cancel_all_after":
        value = p["timeOut"]
        if not re.fullmatch("[0-9]{1,3}", value) or not (
            int(value) == 0 or 10 <= int(value) <= 120
        ):
            raise ValueError("timeOut 必须是 0 或 10 至 120 秒")
    if k == "algo.place_order":
        typ = p["algoOrdType"]
        needed = {
            "trigger": ["trigPx", "trigOrdPx"],
            "trailing_stop": ["activePx", "bboType"],
        }.get(typ, [])
        if any(x not in p for x in needed):
            raise ValueError("缺少策略条件参数")
        if typ == "trailing_stop" and ("callbackRatio" in p) == ("callbackSpread" in p):
            raise ValueError("回调比例与价距须选一个")
    if k in ("algo.amend_order", "algo.cancel_orders", "algo.get_order") and not (
        "algoId" in p or "algoClOrdId" in p
    ):
        raise ValueError("需提供 algoId 或 algoClOrdId")
    if k == "algo.place_order" and typ in ("oco", "conditional"):
        tp = "tpOrdPx" in p and ("tpTrigPx" in p or p.get("tpOrdKind") == "limit")
        sl = "slOrdPx" in p and "slTrigPx" in p
        if (typ == "oco" and not (tp and sl)) or (typ == "conditional" and tp == sl):
            raise ValueError("请检查止盈止损的触发价、委托价和策略类型")
    if writing(e):
        for field in ("sz", "px", "newSz", "newPx", "amt", "lever"):
            if field in p and (
                not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", p[field])
                or Decimal(p[field]) <= 0
            ):
                raise ValueError(field + " 应为正数")


def plan(name, args):
    e = NAMES[name]
    validate(args, SCHEMAS[name])
    params = args.get("params", {})
    rows = params if batch(e) else [params]
    for row in rows:
        conditions(e, row)
    ids = [p["clOrdId"] for p in rows if "clOrdId" in p]
    if batch(e) and "place" in e["key"] and len(ids) != len(set(ids)):
        raise ValueError("批量下单 clOrdId 重复")
    env = args.get("environment", "testnet")
    result = dict(
        endpoint=e["key"],
        environment=env,
        host=HOSTS[env],
        signed=e["signed"],
        path=e["path"] or e["ws_path"],
        demoStatus=e["demo_status"],
        permission=e["permission"],
        limit=e["req_limit"],
        doc=e["doc"],
    )
    if e["kind"] == "rest":
        result["method"] = e["http_method"]
        result["query" if e["body_type"] == "query" else "body"] = params
    else:
        op = "subscribe" if e["kind"] == "ws_subscribe" else e["ws_op"]
        result["frame"] = dict(op=op, args=rows)
        if "requestId" in args:
            result["frame"]["id"] = args["requestId"]
    return result


def configure(permissions):
    global ALLOW
    for item in permissions:
        env, _, key = item.partition(":")
        if env not in HOSTS or key not in ENDPOINTS or not ENDPOINTS[key]["signed"]:
            raise ValueError("--allow 必须为具体环境:私有接口键名")
    ALLOW = frozenset(permissions)
    PENDING.clear()


def invoke(name, args):
    e = NAMES[name]
    req = plan(name, args)
    write = writing(e)
    env = req["environment"]
    enabled = not e["signed"] or env + ":" + e["key"] in ALLOW
    unsupported = env == "testnet" and e["demo_status"] == "unsupported"
    if write and not e["signed"]:
        raise transport.Failure("接口鉴权配置异常")
    if not args.get("execute"):
        preview = dict(
            mode="preview", sent=False, enabled=enabled and not unsupported, request=req
        )
        if write and enabled and not unsupported:
            if len(PENDING) >= 128:
                PENDING.pop(next(iter(PENDING)))
            token = secrets.token_hex(16)
            PENDING[token] = (time.monotonic() + 90, req)
            preview.update(confirmation=token, expiresIn=90)
        return preview
    if unsupported:
        raise transport.Failure("模拟盘不支持该接口，不切换环境")
    if not enabled:
        raise transport.Failure("此环境的私有接口未在本地启动参数中授权")
    if write:
        expires, expected = PENDING.pop(args.get("confirmation"), (0, None))
        if expected != req or expires <= time.monotonic():
            raise transport.Failure("确认码缺失、已使用、已过期或参数变化，未发送")
    return transport.execute(req, args, write)
