# HTX V6 API Skill

面向 HTX 统一账户（UTA）V6 的非官方中文 Skill。可离线查接口、定位错误码、核对请求字段，并指导 AI 进行只读验收。只需 Python 3.9+ 标准库，无须 API Key。内置的只读 MCP 在调用时启动，完成后退出，无需另装服务或开放端口。

## 文件说明

根目录的 [README.md](README.md) 介绍安装、试用和依赖。下表中的 8 个文件都在 [htx-v6-api/](htx-v6-api/) 目录中，安装时请保留目录结构。

| 文件 | 作用 | 什么时候用 |
|---|---|---|
| [SKILL.md](htx-v6-api/SKILL.md) | 定义 AI 何时使用这个 Skill、如何选择工具，以及只读操作的边界。 | 了解或调整 AI 的处理流程。 |
| [agents/openai.yaml](htx-v6-api/agents/openai.yaml) | 设置客户端展示的名称、简短介绍和默认提示词。 | 修改技能卡片或默认提问示例。 |
| [scripts/v6.py](htx-v6-api/scripts/v6.py) | 读取本地索引，按路径、方法键、频道或错误码查询，也能检查请求的顶层字段名。 | 离线查接口、查错或核对参数。 |
| [references/v6.json](htx-v6-api/references/v6.json) | 保存接口路径、参数、权限、限频、模拟盘支持情况、文档链接和错误码快照。 | 核对查询依据或更新索引。 |
| [references/integration.md](htx-v6-api/references/integration.md) | 说明 REST 鉴权、限频、批量响应和 WebSocket 订阅的排查步骤。 | 分析签名失败、部分成功或推送中断。 |
| [references/public.md](htx-v6-api/references/public.md) | 列出公开 MCP 工具的参数示例和验收要点。 | 确定查行情用哪个工具、如何检查返回值。 |
| [scripts/public.py](htx-v6-api/scripts/public.py) | 校验并启动同目录的内置 MCP，发送请求并读取结果。 | 用命令行或支持本地脚本的 AI 客户端查询行情。 |
| [scripts/server.py](htx-v6-api/scripts/server.py) | 通过标准输入输出提供 1 个目录工具和 11 个 HTX 公开查询工具。 | 由 `public.py` 自动调用，也可单独注册为 stdio MCP。 |

**离线查错**只需 `scripts/v6.py` 和 `references/v6.json`。例如，查询 `111803` 可以得到时间戳无效的说明，再按接入指南检查 UTC 格式、时钟与签名时间。

**在线查行情**时，允许执行本地 Python 脚本的 AI 客户端可直接运行 `scripts/public.py`。它只启动随包提供的 `scripts/server.py`，不会连接第三方部署的 MCP。查询数据需要能访问 HTX。

## 快速试用

用 Python 3.9 或更高版本，在包含 `SKILL.md` 的目录运行以下命令。离线查询仅依赖 Python 标准库。

```bash
python3 scripts/v6.py /api/v6/trade/order
python3 scripts/v6.py 111803
python3 scripts/v6.py books20-l2
python3 scripts/v6.py market.get_candles --fields instId,interval
```

第一条会列出相同路径对应的多个 HTTP 方法。最后一条会提示 `interval` 未列入 K 线参数，可查看 `bar` 的定义。字段检查仅比较顶层名称，条件必填、精度、单位和嵌套结构仍需另行核对。

## 试用内置 MCP

下载或克隆仓库后进入 `htx-v6-api` 目录。第一条命令仅检查本地 MCP 通信并列出 11 个查询工具，第二条向 HTX 模拟盘请求 BTC 永续合约行情。

```bash
python3 scripts/public.py catalog
python3 scripts/public.py ticker --instId BTC-USDT-PERP --fetch
```

`public.py` 默认使用 `testnet`，只有显式添加 `--environment production` 才会查询正式环境的公开数据。两个环境之间不会自动切换。若校验失败，请确认 `public.py` 和 `server.py` 来自同一版本。

## 交给 AI 使用

把包含 `SKILL.md` 的目录按原结构放到客户端的技能目录下并命名为 `htx-v6-api`。例如，在支持项目技能的 Codex 中使用 `.agents/skills/htx-v6-api/`。加载 Skill 只会提供使用指引，不会自动注册系统级 MCP 服务。然后试试这些问题。

- 用 $htx-v6-api 调用内置 MCP，查询模拟盘 BTC-USDT-PERP 的当前资金费率。
- 用 $htx-v6-api 解释为什么 HTTP 200 的批量请求仍然有失败项。
- 用 $htx-v6-api 核对 books20-l2 的订阅路径、参数和首包验收要求。

## 数据与边界

索引来自 `htx_uta_v6` 0.1.0 的 2027-01-01 离线快照，包括 93 个 REST 接口、20 个 WebSocket 订阅条目、6 个 WebSocket 交易操作和 320 个状态及错误码。收录接口不代表已在线验证。更新规则请核对 [HTX 官方统一账户文档](https://www.htx.com/zh-cn/opend/utaApiPages/)。

如果客户端只支持注册 MCP、不能运行 Skill 脚本，可将 `python3` 设置为 stdio 启动命令，参数依次为 `-I`、`-B` 和 `scripts/server.py` 的实际绝对路径。直接注册后，调用网络工具即会发起公开 GET 请求，`--fetch` 仅适用于命令行适配器。本服务不支持账户访问、下单、撤单或转账。
