# 公开工具与验收

内置 MCP 2.0.0 有 1 个离线目录、119 个扩展工具和 11 个公开 GET 别名。此页说明公开查询别名。本地调用时使用下表参数。若改用已注册的工具，先检查客户端公开的工具 schema。服务端工具名是下表名称加前缀 `htx_v6_`，客户端可能再加命名空间。不要猜测不存在的账户、交易、WebSocket 工具。

| 名称 | 本地命令的参数示例 | 核验要点 |
|---|---|---|
| catalog | 无 | 读取支持的工具、参数与环境，无需联网 |
| time | 无 | 确认 ts 存在，核对该接口的单位后再算钟差 |
| instrument | --instType SPOT --instId BTC-USDT | 匹配产品及精度，勿把最小数量当最小金额 |
| ticker | --instId BTC-USDT-PERP | 产品、最新价、行情时间 |
| books | --instId BTC-USDT --sz 5 | 两侧档位、价格顺序、数量及时间 |
| candles | --instId BTC-USDT --bar 1H --limit 24 | 时间去重、周期和未完结 K 线 |
| trades | --instId BTC-USDT --limit 20 | 成交方向、数量单位、时间范围 |
| funding_rate | --instId BTC-USDT-PERP | 区分当前预估和已结算费率 |
| funding_history | --instId BTC-USDT-PERP --limit 20 | 以实际结算时间计算间隔 |
| open_interest | --instFamily BTC-USDT | 工具固定 PERP，核对产品及张数或币数 |
| mark_price | --instFamily BTC-USDT | 工具固定 PERP，区分标记价、指数价、最新成交价 |
| price_limit | --instId BTC-USDT-PERP | 上下限适用条件与时点 |

## 调用

注册工具直接使用 JSON，例如 `htx_v6_candles` 的参数为 `{"instId":"BTC-USDT","bar":"1H","limit":24,"environment":"testnet"}`。本地脚本使用下列形式，不需要在本机开放端口。

```bash
python3 scripts/public.py catalog
python3 scripts/public.py time --fetch
python3 scripts/public.py funding_rate --instId BTC-USDT-PERP --environment testnet --fetch
```

从 Skill 目录运行 `scripts/public.py`，它按文件位置找到同目录的 `server.py`，校验源码后通过 stdio 发起调用。服务脚本、传输模块和接口清单必须来自同一版本。整份 Skill 可以移动。校验失败时请恢复匹配文件，不绕过保护。无需单独部署服务端，也不会自动连接其他 MCP。

本地脚本的 `catalog` 只读取工具清单。其他命令需要 `--fetch`，参数有效时向 HTX 发起一次公开 GET 请求。直接通过 MCP 客户端调用网络工具则无需该命令行选项。工具的默认环境均为模拟盘。

- MCP 接收整数 limit（1–100，默认 20）和 sz（1–20，默认 5）。只在表中支持的工具上传入。网络请求默认 testnet，catalog 不传环境。不要把 MCP 约束当成交易所的全局规则。
- 查询多个工具时串行，每次至少间隔 0.3 秒，遇限频停止本轮并报告。不要重放写操作。若只需要静态规则，不调用 --fetch。
- 从结果的 environment、url、data 读出来源和数据，MCP 的 content 可能嵌套 JSON 文本。工具已转换原始响应，无法观察的原始 HTTP 状态、限速头、原始 code 均标未观测。仅有目录或握手成功不能判定网络可达。
- 用 Decimal 处理价格与数量，保留原始小数及单位。费率从小数转百分数乘 100。不要对未知币种面值、结算周期或时间戳单位作默认假设。
- 24 根 1H K 线未必覆盖 24 个完整小时。核实时间排序及闭合状态，缺失时给出实际覆盖范围。单次快照不能证明连续可用、延迟分位数或推送完整性。
