# HTX V6 API Skill

面向 HTX 统一账户（UTA）V6 的非官方中文 Skill。可离线查接口、定位错误码、核对请求字段，并指导 AI 进行只读验收。无须提供 API Key。

## 快速试用

用 Python 3.9 或更高版本，在包含 `SKILL.md` 的目录运行以下命令。离线查询仅依赖 Python 标准库。

```bash
python3 scripts/v6.py /api/v6/trade/order
python3 scripts/v6.py 111803
python3 scripts/v6.py books20-l2
python3 scripts/v6.py market.get_candles --fields instId,interval
```

第一条会列出相同路径对应的多个 HTTP 方法。最后一条会提示 `interval` 未列入 K 线参数，可查看 `bar` 的定义。字段检查仅比较顶层名称，条件必填、精度、单位和嵌套结构仍需另行核对。

## 交给 AI 使用

把包含 `SKILL.md` 的目录按原结构放到客户端的技能目录下并命名为 `htx-v6-api`。例如，在支持项目技能的 Codex 中使用 `.agents/skills/htx-v6-api/`。然后试试这些问题。

- 用 $htx-v6-api 解释为什么 HTTP 200 的批量请求仍然有失败项。
- 用 $htx-v6-api 核对 books20-l2 的订阅路径、参数和首包验收要求。

## 数据与边界

索引来自 `htx_uta_v6` 0.1.0 的 2027-01-01 离线快照，包括 93 个 REST 接口、20 个 WebSocket 订阅条目、6 个 WebSocket 交易操作和 320 个状态及错误码。收录接口不代表已在线验证。更新规则请核对 [HTX 官方统一账户文档](https://www.htx.com/zh-cn/opend/utaApiPages/)。

在线公开行情需要另行连接兼容的 MCP 服务。本仓库不包含 MCP 服务端。`scripts/public.py` 是可选的本地适配器，仅在项目根目录已有匹配校验值的 `server.py`、且 Skill 位于该项目的 `.agents/skills/htx-v6-api/` 时使用。默认模拟盘，网络查询须显式传入 `--fetch`。不支持账户访问、下单、撤单或转账。
