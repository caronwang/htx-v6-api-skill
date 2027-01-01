# 完整版 MCP 调用

在本目录的上一级运行 `python3 -B scripts/server.py`，使用标准输入输出接收 MCP JSON-RPC。客户端需要保持同一进程。仅使用 `--http` 时为 1.0.0 兼容服务，提供 11 个公开别名和目录，私有接口关闭。公开别名仍可通过 public.py 使用。

## 离线预览

```sh
python3 -B scripts/check_mcp.py
python3 -B scripts/check_mcp.py trade.place_order '{"instId":"BTC-USDT","side":"buy","tdMode":"cross","ordType":"limit","px":"60000","sz":"0.001"}'
python3 -B scripts/check_mcp.py ws.market.books '{"channel":"books20","instId":"BTC-USDT-PERP"}'
```

check_mcp.py 的末尾 JSON 是 params，批量接口传数组。脚本仅预览扩展工具，拒绝旧版公开别名。不要传凭据或个人信息。工具 schema 见 tools/list，查询参数解释用 v6.py 传接口键名。

## 已授权的客户端

- 通过 stdio 结构化调用，例如 `{"name":"htx_v6_market_get_ticker","arguments":{"environment":"testnet","params":{"instId":"BTC-USDT-PERP"},"execute":true}}`。WebSocket 需要 websocket-client 1.7 至 2.0 之前的版本。WS 订阅支持 maxMessages 和 waitSeconds，达到限制后退订并断开，不能充当常驻推送服务。
- 默认没有任何私有接口授权。仅客户端所有者可在启动时按需设置 `--allow 环境:接口键名`。密钥由本机安全注入，模拟盘和实盘分隔。HMAC 使用标准库，Ed25519 需要 cryptography。请勿从对话、日志、配置或环境中提取凭据。私有数据只展示与请求有关的最少信息。
- 私有写入在授权后仍需要先预览，再由用户核对并批准具体操作。保持同一会话和完全相同的参数，使用预览返回的一次性 confirmation（90 秒有效）及 execute=true。确认码不代表人的批准。涉及资金或权限变更时遵守客户端审批流程。不要自动提交、重试或跨环境执行。
- 预览只进行本地结构校验。模拟盘不支持的接口会拦截。响应应核对环境、code 和逐项 sCode。部分成功时保留已成功的订单并逐项核对。写操作结果未知时先查询状态。
