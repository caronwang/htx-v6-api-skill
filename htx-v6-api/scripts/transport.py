"""One exchange request per call. No redirects, reconnects or retries."""
import base64
from contextlib import contextmanager, suppress
import datetime
import gzip
import hmac
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import quote, urlencode

LIMIT = 4 * 1024 * 1024


class Failure(Exception):
    pass


class Rejected(Failure):
    def __init__(self, result):
        self.result = result
        super().__init__("HTX rejected request")


def required(prefix, key):
    value = os.getenv(prefix + key)
    if not value:
        raise Failure("本机缺少配置 " + prefix + key)
    return value


def query_string(params):
    return urlencode(
        sorted(
            (k, str(v).lower() if isinstance(v, bool) else v) for k, v in params.items()
        ),
        quote_via=quote,
    )


def auth(prefix, method, host, path, params):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    key = required(prefix, "API_KEY")
    secret = required(prefix, "SECRET")
    content = "\n".join(
        [method, host.lower(), path, query_string(dict(params, timestamp=stamp))]
    ).encode()
    alg = os.getenv(prefix + "ALGORITHM", "HMAC")
    if alg == "HMAC":
        sig = hmac.digest(secret.encode(), content, "sha256")
    elif alg == "ED25519":
        try:
            from cryptography.hazmat.primitives.serialization import (
                load_pem_private_key,
            )
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PrivateKey,
            )

            signer = load_pem_private_key(secret.encode(), password=None)
            if not isinstance(signer, Ed25519PrivateKey):
                raise ValueError()
            sig = signer.sign(content)
        except Exception:
            raise Failure("Ed25519 签名不可用，请检查 cryptography 与 PEM 私钥格式") from None
    else:
        raise Failure("未知签名算法")
    return key, stamp, base64.b64encode(sig).decode()


def clean(x):
    if isinstance(x, list):
        return [clean(y) for y in x]
    if not isinstance(x, dict):
        return x
    result = {}
    for k, v in x.items():
        if re.search(
            r"secret|accesskey|apikey|privatekey|passphrase|sign(ature)?$|token|password",
            re.sub("[^a-z]", "", k.lower()),
        ):
            result[k] = "[redacted]"
        elif k.lower() in ("msg", "smsg", "message") and v:
            result[k] = "[see code]"
        else:
            result[k] = clean(v)
    return result


def decode(raw):
    if isinstance(raw, bytes) and raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError()
    msg = json.loads(raw, parse_float=str)
    if not isinstance(msg, dict):
        raise ValueError()
    return msg


@contextmanager
def key_output(prefix, req):
    # Reserve before a key can be created. Never put generated credentials in MCP output.
    if req["endpoint"] != "subaccount.create_api_key":
        yield None
        return
    path = Path(required(prefix, "NEW_KEY_FILE"))
    if not path.is_absolute() or os.name != "posix":
        raise Failure("创建子账户密钥要求 POSIX 本机的安全绝对路径")
    try:
        meta = path.parent.stat()
        if meta.st_uid != os.getuid() or meta.st_mode & 0o077:
            raise PermissionError()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        raise Failure("无法预留新密钥文件，请使用仅本人可访问的目录和未使用的文件名") from None
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        yield out


def rest(req, prefix):
    host, path, method = req["host"], req["path"], req["method"]
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    params = dict(req.get("query", {}))
    data = req.get("body")
    if isinstance(data, dict):
        data = data.copy()
    for group in (params, data):
        if isinstance(group, dict) and "accessKey" in group:
            group["accessKey"] = required(prefix, "TARGET_ACCESS_KEY")
    if req["signed"]:
        key, stamp, sig = auth(prefix, method, host, path, params)
        headers.update({"API-KEY": key, "API-SIGN": sig, "API-TIMESTAMP": stamp})
    url = path + ("?" + query_string(params) if params else "")
    body = None if data is None else json.dumps(data, separators=(",", ":")).encode()
    conn = http.client.HTTPSConnection(host, timeout=8)
    try:
        with key_output(prefix, req) as keyfile:
            conn.request(method, url, body=body, headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                if resp.status == 429:
                    raise Failure("HTTP 429 限频，未重试")
                if resp.status == 408 or resp.status >= 500:
                    raise OSError()
                raise Failure("HTTP %d，未重试" % resp.status)
            msg = decode(resp.read(LIMIT + 1))
            if keyfile is not None and str(msg.get("code")) == "0":
                json.dump(msg, keyfile)
                keyfile.flush()
                os.fsync(keyfile.fileno())
                return {"code": "0", "data": [{"savedLocally": True}]}
            return msg
    finally:
        conn.close()


def websocket_call(req, options, prefix):
    try:
        import websocket

        if not hasattr(websocket, "create_connection"):
            raise ImportError()
    except ImportError:
        raise Failure("请安装 websocket-client>=1.7,<2") from None
    host, path = req["host"], req["path"]
    frame = dict(req["frame"])
    frame.setdefault("id", secrets.token_hex(10))
    sub = frame["op"] == "subscribe"
    ws = websocket.create_connection(
        "wss://" + host + path, timeout=8, redirect_limit=0, http_no_proxy=["*"]
    )

    def send(message):
        ws.send(json.dumps(message, separators=(",", ":")))

    def recv(deadline):
        pending = False
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError()
            ws.settimeout(min(12, left))
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                if time.monotonic() >= deadline or left <= 12:
                    raise TimeoutError()
                if pending:
                    raise OSError()
                ws.send("ping")
                pending = True
                continue
            if raw in ("pong", b"pong"):
                pending = False
                continue
            if raw in ("ping", b"ping"):
                ws.send("pong")
                continue
            msg = decode(raw)
            if msg.get("event") == "error":
                raise Rejected(
                    dict(
                        environment=req["environment"],
                        endpoint=req["endpoint"],
                        status="error",
                        code=clean(msg).get("code"),
                    )
                )
            return msg

    try:
        if ws.getstatus() != 101:
            raise Failure("WebSocket 握手失败，未登录")
        if req["signed"]:
            key, stamp, sig = auth(prefix, "GET", host, path, {})
            send(
                dict(op="login", args=[dict(accessKey=key, timestamp=stamp, sign=sig)])
            )
            login = recv(time.monotonic() + 8)
            if login.get("event") != "login" or str(login.get("code")) != "0":
                raise Failure("WS 登录未成功，未发送业务请求")
        send(frame)
        ack = recv(time.monotonic() + 8)
        if not sub:
            if ack.get("id") != frame["id"] or ack.get("op") != frame["op"]:
                raise ValueError()
            return ack
        channel = frame["args"][0]["channel"]
        if (
            ack.get("event") != "subscribe"
            or ack.get("arg", {}).get("channel") != channel
            or str(ack.get("code", "0")) != "0"
        ):
            raise Failure("订阅未确认")
        deadline = time.monotonic() + options.get("waitSeconds", 10)
        events = []
        total = 0
        try:
            while len(events) < options.get("maxMessages", 1):
                try:
                    msg = recv(deadline)
                except TimeoutError:
                    break
                if msg.get("arg", {}).get("channel") != channel or "data" not in msg:
                    continue
                total += len(json.dumps(msg))
                if total > LIMIT:
                    raise Failure("推送过大，请降低 maxMessages")
                events.append(msg)
        finally:
            with suppress(Exception):
                send(dict(op="unsubscribe", args=frame["args"]))
        return dict(code="0", data=events, subscribed=True, received=len(events))
    finally:
        with suppress(Exception):
            ws.close(timeout=1)


def execute(req, args, write):
    prefix = "HTX_V6_" + req["environment"].upper() + "_"
    try:
        msg = (
            rest(req, prefix) if "method" in req else websocket_call(req, args, prefix)
        )
        if "code" not in msg:
            raise ValueError()
        code = str(msg["code"])
        rows = msg.get("data", [])
        if code == "0" and ("data" not in msg or not isinstance(rows, list)):
            raise ValueError()
        bad = any(
            isinstance(row, dict) and str(row.get("sCode", "0")) != "0" for row in rows
        )
        result = dict(
            environment=req["environment"],
            endpoint=req["endpoint"],
            response=clean(msg),
        )
        if code != "0" or bad:
            result.update(
                status="partial" if code == "2" or (bad and code == "0") else "error",
                retried=False,
            )
            raise Rejected(result)
        if write and (
            "place" in req["endpoint"]
            or "amend" in req["endpoint"]
            or isinstance(req.get("body"), list)
            or req["endpoint"].startswith("ws.trade.")
        ):
            expected = req.get("body", req.get("frame", {}).get("args", {}))
            if len(rows) != (len(expected) if isinstance(expected, list) else 1):
                raise ValueError()
            if any(not isinstance(row, dict) for row in rows):
                raise ValueError()
            if "place" in req["endpoint"]:
                required_id = (
                    "algoId" if req["endpoint"].startswith("algo.") else "ordId"
                )
                if any(not row.get(required_id) for row in rows):
                    raise ValueError()
        result["status"] = "acknowledged" if write else "ok"
        return result
    except Failure:
        raise
    except Exception:
        raise Failure(
            "写请求结果未知，先核对记录，禁止自动重发" if write else "读取失败，请检查网络、协议和响应大小"
        ) from None
