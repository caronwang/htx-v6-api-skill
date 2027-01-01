# HTX V6 API Skill · 2.0.0

面向 HTX 统一账户（UTA）V6 的非官方中文 Skill，内置本地 MCP 2.0.0。可以离线查接口、查错误码、预览订单，也可以通过授权的 MCP 客户端查询行情、访问账户和调用交易接口。默认使用模拟盘，私有权限默认关闭。

## 安装与升级

使用 Python 3.9 或更高版本。下载仓库或执行以下命令，进入包含 `SKILL.md` 的目录。

```bash
git clone https://github.com/caronwang/htx-v6-api-skill.git
cd htx-v6-api-skill/htx-v6-api
python3 -B scripts/check_mcp.py
```

自检只在本地进行，无需联网或 API Key。预期返回 `version=2.0.0`、`tools=131`、`endpoints=119`、`restPreview=OK`、`wsPreview=OK`、`privateEnabled=false` 和 `sent=false`。这验证了工具发现和订单预览，未验证交易所在线响应或个人账户权限。

将整个 [htx-v6-api](htx-v6-api/) 目录放入客户端的技能目录，例如 Codex 项目中的 `.agents/skills/htx-v6-api/`。从 1.x 升级时请先备份本地改动，整套更新后在实际安装目录重新自检。混用不同版本的文件会导致校验失败。已注册的 MCP 客户端需重新启动对应的服务进程并刷新工具列表。

## 选择调用方式

| 使用场景 | 入口 | 行为 |
|---|---|---|
| 离线查文档和错误码 | `scripts/v6.py` | 读取静态索引，无需网络 |
| 自检或订单预览 | `scripts/check_mcp.py` | 启动本地 stdio 服务，验证请求结构，不发送订单 |
| 查公开行情 | `scripts/public.py` | 按需启动内置服务，联网查询需加 `--fetch` |
| 完整 MCP 2.0.0 | `scripts/server.py` | 默认 stdio，提供 119 个扩展工具、11 个公开查询别名和 1 个目录工具 |
| 旧版 HTTP 兼容模式 | `scripts/server.py --http` | 仅限本机的 11 个公开查询别名和 1 个目录工具，私有接口关闭 |

### 离线试用

以下命令都在 `htx-v6-api/` 目录执行。订单示例使用虚构参数，仅生成预览。

```bash
python3 -B scripts/v6.py 111803
python3 -B scripts/v6.py trade.place_order
python3 -B scripts/v6.py books20-l2
python3 -B scripts/public.py catalog
python3 -B scripts/check_mcp.py trade.place_order '{"instId":"BTC-USDT","side":"buy","tdMode":"cross","ordType":"limit","px":"60000","sz":"0.001"}'
```

### 公开行情查询

下一条命令会向 HTX 模拟盘发起公开 GET 请求。查询正式市场需要显式指定 `--environment production`。两个环境不会自动切换。

```bash
python3 -B scripts/public.py ticker --instId BTC-USDT-PERP --fetch
```

### 注册完整 MCP

支持执行本地脚本的客户端可直接使用上述命令。加载 Skill 不会自动注册常驻 MCP，也不会连接第三方服务器。要让客户端直接列出工具，可按客户端支持的格式配置 stdio。下面的两个绝对路径需要替换为实际路径。

```json
{
  "mcpServers": {
    "htx-v6": {
      "command": "/absolute/path/to/python3",
      "args": ["-I", "-B", "/absolute/path/to/htx-v6-api/scripts/server.py"]
    }
  }
}
```

预览和 REST HMAC 可使用 Python 标准库。实际连接 WebSocket 需要 `websocket-client`，Ed25519 签名需要 `cryptography`。在同一个 Python 环境中安装可选依赖。

```bash
python3 -m pip install -r scripts/requirements.txt
```

**权限和执行边界**

- 119 个扩展工具默认 `environment=testnet`、`execute=false`。11 个旧版公开查询别名由 MCP 直接调用时会联网，`--fetch` 是 `public.py` 的命令行选项。
- 上面的配置未授权任何私有接口。账户与交易操作需要客户端所有者按环境和接口显式授权，并在本机安全提供对应环境的凭据。不要将密钥写入仓库、聊天或日志。
- 写操作应先预览，由用户确认环境、产品、方向和数量等具体参数，再在同一会话按原参数提交。一次性确认码有效期为 90 秒。结果不明时先查状态，避免重复提交。详见[完整调用说明](htx-v6-api/references/mcp.md)。

## 文件说明

[htx-v6-api/](htx-v6-api/) 包含以下 14 个文件。

| 文件 | 作用 |
|---|---|
| [SKILL.md](htx-v6-api/SKILL.md) | 定义 AI 的使用流程、环境选择和操作边界。 |
| [agents/openai.yaml](htx-v6-api/agents/openai.yaml) | 设置客户端显示名称、简介和默认提示词。 |
| [scripts/server.py](htx-v6-api/scripts/server.py) | 提供 MCP 协议入口、工具发现、请求分发和 HTTP 兼容模式。 |
| [scripts/gateway.py](htx-v6-api/scripts/gateway.py) | 根据接口定义生成工具，校验参数、权限和交易确认。 |
| [scripts/transport.py](htx-v6-api/scripts/transport.py) | 处理 REST、WebSocket、签名、响应解析和错误脱敏。 |
| [scripts/endpoints.json](htx-v6-api/scripts/endpoints.json) | 提供服务运行时读取的 119 个接口定义。 |
| [scripts/requirements.txt](htx-v6-api/scripts/requirements.txt) | 列出 WebSocket 和 Ed25519 可选依赖。 |
| [scripts/check_mcp.py](htx-v6-api/scripts/check_mcp.py) | 离线检查版本、工具映射及 REST 和 WebSocket 订单预览。 |
| [scripts/public.py](htx-v6-api/scripts/public.py) | 校验内置服务文件并发起本地目录查询或公开行情调用。 |
| [scripts/v6.py](htx-v6-api/scripts/v6.py) | 按接口、频道和错误码检索离线索引，检查顶层字段名。 |
| [references/v6.json](htx-v6-api/references/v6.json) | 保存文档快照、字段、限频、模拟盘标注和错误码。 |
| [references/mcp.md](htx-v6-api/references/mcp.md) | 说明完整 MCP 的调用方式、授权和确认流程。 |
| [references/public.md](htx-v6-api/references/public.md) | 列出公开查询的参数示例和验收要点。 |
| [references/integration.md](htx-v6-api/references/integration.md) | 说明 REST 鉴权、限频、批量响应和 WebSocket 排障步骤。 |

## 交给 AI 使用

- 用 $htx-v6-api 离线预览一笔模拟盘 BTC-USDT 限价买单，价格 60000，数量 0.001，不要提交。
- 用 $htx-v6-api 调用内置 MCP，查询模拟盘 BTC-USDT-PERP 的当前资金费率。
- 用 $htx-v6-api 解释为什么 HTTP 200 的批量请求仍然有失败项。

## 数据与边界

索引来自 `htx_uta_v6` 0.1.0 的 2027-01-01 离线快照，包括 93 个 REST 接口、20 个 WebSocket 订阅条目、6 个 WebSocket 交易操作和 320 个状态及错误码。收录接口不代表已在线验证。更新规则请核对 [HTX 官方统一账户文档](https://www.htx.com/zh-cn/opend/utaApiPages/)。
