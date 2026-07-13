# TBuscar

TBuscar 是一个面向加密货币永续合约的 AI 交易 Agent 示例项目。项目使用 DeepSeek 进行多轮推理和工具调用，从 Binance 获取行情与测试账户数据，并通过本地 Chroma 向量数据库检索交易策略知识，最终给出或执行开仓、持仓、平仓决策。

> **重要提示**：本项目包含自动下单能力，仅适合学习、开发和测试。当前交易接口指向 Binance Demo/Testnet，但错误配置仍可能带来风险。请勿直接连接真实资金账户，也不要将 API Key 提交到代码仓库。

## 主要功能

- 使用 DeepSeek `deepseek-chat` 模型完成交易分析和多轮 Tool Calling
- 获取 Binance K 线数据，并生成价格、成交量和涨跌幅摘要
- 查询 Binance USDT 永续合约测试账户余额与当前持仓
- 支持 BTCUSDT 等交易对的市价开多和全部平仓
- 使用 `BAAI/bge-small-zh-v1.5` 生成中文文本向量
- 使用 Chroma 构建本地 Markdown 交易知识库
- 提供交互式问答和定时自动交易两种运行模式

## 工作流程

```text
用户输入 / 定时任务
        │
        ▼
DeepSeek 交易 Agent
        │
        ├── 查询账户余额与持仓
        ├── 获取 Binance K 线
        ├── 检索本地交易知识库
        └── 判断开多、平仓或等待
                    │
                    ▼
             Binance 测试环境
```

当前内置策略只支持做多，主要分析 BTCUSDT 的 15 分钟 K 线。Agent 会综合近期价格方向、均线位置、成交量、反转形态和未实现盈亏进行判断。已有多单时不会重复开多，只会选择继续持有或平仓。

## 项目结构

```text
TBuscar/
├── agent.py          # Binance 请求签名、余额、持仓及下单操作
├── chat.py           # DeepSeek Agent、工具定义和运行入口
├── build_index.py    # Markdown 知识库切分与向量索引构建
├── knowledge/        # 本地交易知识文档，放置 Markdown 文件
├── vector_db/        # Chroma 向量数据库（运行后生成）
├── requirements.txt  # Python 依赖
└── .env              # 本地环境变量，请勿提交
```

## 环境要求

- Python 3.11（推荐）
- 可访问 DeepSeek API 与 Binance API 的网络环境
- DeepSeek API Key
- Binance Demo/Testnet API Key 与 Secret Key

首次加载嵌入模型时会从 Hugging Face 下载 `BAAI/bge-small-zh-v1.5`，需要一定时间和磁盘空间。

## 安装

### 1. 创建虚拟环境

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

## 配置

在项目根目录创建 `.env`：

```dotenv
DEEPSEEK_API_KEY=你的_DeepSeek_API_Key
BINANCE_API_KEY=你的_Binance_测试网_API_Key
BINANCE_SECRET_KEY=你的_Binance_测试网_Secret_Key
```

目前 `chat.py` 会从 `.env` 读取 `DEEPSEEK_API_KEY`；`agent.py` 中的 Binance 凭据仍以常量方式使用。运行前请将 `API_KEY` 和 `SECRET_KEY` 改为你自己的测试网凭据。生产使用时应进一步改为通过环境变量读取，避免密钥泄露。

项目还在 `agent.py` 和 `chat.py` 中默认设置了本地代理：

```python
PROXIES = {
    "http": "http://127.0.0.1:7890",
    "https": "http://127.0.0.1:7890",
}
```

如果你的代理端口不同，请修改对应地址；不使用代理时，需要移除请求中的 `proxies` 参数或将代理配置调整为适合当前网络的值。

## 构建本地知识库

当前 `knowledge/` 目录需要由使用者自行添加内容。将交易策略、技术分析、仓位管理或风险控制等 Markdown 文档放入该目录，例如：

```text
knowledge/
├── risk-management.md
├── macd-strategy.md
└── position-sizing.md
```

随后执行：

```bash
python build_index.py
```

脚本会：

1. 递归读取 `knowledge/` 中的 `.md` 文件；
2. 将文档切分为带重叠的文本块；
3. 使用中文嵌入模型生成向量；
4. 重建并保存到 `vector_db/`。

如果 `knowledge/` 中没有 Markdown 文件，索引构建会直接报错。

## 使用方法

### 交互式模式

```bash
python chat.py
```

启动后可以输入自然语言问题，例如：

```text
分析一下当前 BTCUSDT 行情
查询当前账户余额和持仓
根据 15 分钟 K 线给出交易决策
```

输入 `exit` 或 `quit` 退出。

> 交互式模式中的模型具备调用下单和平仓工具的能力。提出交易指令前，请确认当前使用的是测试账户。

### 自动交易模式

```bash
python chat.py auto
```

默认每 300 秒执行一轮。也可以在第二个参数中指定间隔秒数：

```bash
python chat.py auto 600
```

每轮会依次查询 BTCUSDT 持仓、USDT 可用余额和 50 根 15 分钟 K 线，再由模型判断开多、平仓或等待。

### 单独测试 Binance 交易功能

```bash
python agent.py
```

请谨慎使用此入口：当前脚本会直接尝试使用约 200 USDT 下 BTCUSDT 永续合约测试单，而不仅仅是查询接口。

## Agent 可用工具

| 工具 | 作用 |
| --- | --- |
| `search_knowledge_base` | 从本地 Chroma 知识库检索交易知识 |
| `get_balance` | 查询合约账户的 USDT 可用余额 |
| `check_position` | 查询指定交易对的持仓方向、数量和盈亏 |
| `fetch_klines` | 获取指定交易对和周期的 K 线数据 |
| `open_long` | 使用指定 USDT 金额市价开多 |
| `close_all` | 市价平掉指定交易对的全部持仓 |

## 当前限制

- 交易策略仅支持做多，不支持主动开空。
- 自动模式固定分析 BTCUSDT 与 15 分钟 K 线。
- 下单数量统一保留三位小数，没有根据每个交易对的 `stepSize`、`minQty` 和 `minNotional` 动态处理。
- 行情接口、现货 Demo API 和合约 Testnet API 使用了不同的 Binance 地址。
- 网络代理地址写在源码中，需要按运行环境手动调整。
- Binance 凭据当前写在 `agent.py` 中，正式使用前必须改为安全的密钥管理方式。
- 项目没有止损委托、重试、告警、持久化日志和完整测试，不适合作为无人值守的生产交易系统。

## 安全建议

- 只创建测试网 API Key，并限制其权限和来源 IP。
- 不要给 API Key 开启提现权限。
- 如果密钥曾经写入或提交到代码仓库，请立即撤销并重新生成。
- 自动模式运行前，先在交互式模式验证余额、持仓和行情接口。
- 为自动下单增加最大仓位、单日亏损、止损和人工确认机制后，再进行更长时间测试。

## 免责声明

本项目仅用于技术学习和实验，不构成任何投资建议。数字资产和合约交易具有高风险，使用者应自行评估并承担由运行、修改或部署本项目产生的全部后果。
