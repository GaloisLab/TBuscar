import json
import os
import time
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

from agent import (
    get_futures_usdt_balance,
    open_long_position,
    close_position,
    get_position,
)

load_dotenv()

# ── 初始化 ──────────────────────────────────────────────

client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)

embeddings = HuggingFaceEmbeddings(model_name="BAAI/bge-small-zh-v1.5")

db = Chroma(
    persist_directory="vector_db",
    embedding_function=embeddings,
)

MODEL = "deepseek-chat"

# ── 工具定义 ────────────────────────────────────────────

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": (
                "在本地 Markdown 加密货币交易策略知识库中搜索相关内容。"
                "当你需要查找交易策略、技术分析方法、风控规则或任何知识库"
                "中可能存在的专业知识时，调用此工具。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "搜索查询语句，应提取用户问题中的核心关键词，"
                            "例如 '止损策略'、'MACD 金叉'、'仓位管理'"
                        ),
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_balance",
            "description": (
                "查询合约账户 USDT 可用余额，返回当前可用于交易的资金数量。"
                "在决定开仓前必须先调用此工具了解还有多少资金。"
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_long",
            "description": (
                "使用指定数量的 USDT 保证金市价开多永续合约。"
                "确定做多信号后调用此工具执行交易。"
                "参数 symbol 为交易对如 'BTCUSDT'、'ETHUSDT'，"
                "usdt_amount 为投入的保证金金额。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "交易对符号，如 'BTCUSDT'、'ETHUSDT'。",
                    },
                    "usdt_amount": {
                        "type": "number",
                        "description": "投入的 USDT 保证金金额。",
                    },
                },
                "required": ["symbol", "usdt_amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_position",
            "description": (
                "查询指定交易对当前是否持有仓位。"
                "在决定开仓或平仓前务必调用此工具，了解当前持仓方向、数量和未实现盈亏。"
                "返回 has_position、direction、quantity、entry_price、unrealized_pnl 等字段。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "交易对符号，如 'BTCUSDT'、'ETHUSDT'。",
                    },
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_all",
            "description": (
                "市价平仓指定交易对的全部当前持仓（多单或空单），"
                "释放保证金。检测到反转信号或止盈止损条件时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "交易对符号，如 'BTCUSDT'、'ETHUSDT'。",
                    },
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_klines",
            "description": (
                "从 Binance 交易所获取指定交易对的 K 线数据。"
                "当用户询问行情、价格走势、K线数据或需要查看某个币种的历史数据时调用此工具。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": (
                            "交易对符号，例如 'BTCUSDT'、'ETHUSDT'、'CAKEUSDT'。"
                            "如果用户只说币名，自动补全为 XXXUSDT 格式。"
                        ),
                    },
                    "interval": {
                        "type": "string",
                        "description": (
                            "K 线时间间隔。支持: 1m, 5m, 15m, 30m, 1h, 4h, 1d, 1w。"
                            "默认使用 1h。用户说'日线'用 1d，'4小时'用 4h，'分钟'用 1m。"
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回的 K 线数量，默认 24 根，最大 500。",
                    },
                },
                "required": ["symbol"],
            },
        },
    },
]


def execute_tool(name: str, arguments: dict[str, Any]) -> str:
    """执行工具调用并返回结果字符串。"""
    if name == "search_knowledge_base":
        query = arguments.get("query", "")
        if not query.strip():
            return "[工具错误] 搜索查询为空"

        docs = db.similarity_search(query, k=4)

        if not docs:
            return f"关于「{query}」未在知识库中找到相关内容。"

        results = []
        for i, doc in enumerate(docs, 1):
            source = doc.metadata.get("source", "unknown")
            content = doc.page_content.strip()
            results.append(f"[{i}] 来源: {source}\n{content}")

        return "\n\n---\n\n".join(results)

    if name == "get_balance":
        try:
            balance = get_futures_usdt_balance()
            return json.dumps({
                "success": True,
                "balance": balance,
                "message": f"当前 USDT 可用余额: {balance}",
            }, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"success": False, "error": str(e)}, ensure_ascii=False)

    if name == "open_long":
        symbol = arguments.get("symbol", "BTCUSDT").upper()
        usdt_amount = float(arguments.get("usdt_amount", 0))
        try:
            result = open_long_position(symbol, usdt_amount)
            return json.dumps({
                "success": True,
                "orderId": result.get("orderId"),
                "symbol": result.get("symbol"),
                "status": result.get("status"),
                "executedQty": result.get("executedQty"),
                "cummulativeQuoteQty": result.get("cummulativeQuoteQty"),
            }, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"success": False, "error": str(e)}, ensure_ascii=False)

    if name == "check_position":
        symbol = arguments.get("symbol", "BTCUSDT").upper()
        try:
            result = get_position(symbol)
            return json.dumps(result, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"success": False, "error": str(e)}, ensure_ascii=False)

    if name == "close_all":
        symbol = arguments.get("symbol", "BTCUSDT").upper()
        try:
            result = close_position(symbol)
            return json.dumps(result, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"success": False, "error": str(e)}, ensure_ascii=False)

    if name == "fetch_klines":
        import requests
        from datetime import datetime, timezone

        symbol = arguments.get("symbol", "BTCUSDT").upper()
        interval = arguments.get("interval", "1h")
        limit = min(int(arguments.get("limit", 24)), 500)

        proxies = {
            "http": "http://127.0.0.1:7890",
            "https": "http://127.0.0.1:7890",
        }

        try:
            r = requests.get(
                "https://api.binance.com/api/v3/klines",
                params={"symbol": symbol, "interval": interval, "limit": limit},
                timeout=15,
                proxies=proxies,
            )
            r.raise_for_status()
            raw_data = r.json()
        except requests.RequestException as e:
            return f"[API 错误] 获取 {symbol} K线失败: {e}"

        if not raw_data:
            return f"[API 返回] {symbol} 没有获取到 K 线数据。"

        # 解析 Binance K线格式
        klines = []
        for row in raw_data:
            klines.append({
                "open_time": datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            })

        total = len(klines)
        if total <= 10:
            return json.dumps({"symbol": symbol, "interval": interval, "klines": klines}, ensure_ascii=False, indent=2)

        # 数据较多时：返回最新5根 + 摘要统计
        latest = klines[-5:]
        closes = [k["close"] for k in klines]
        highs = [k["high"] for k in klines]
        lows = [k["low"] for k in klines]
        volumes = [k["volume"] for k in klines]

        summary = {
            "symbol": symbol,
            "interval": interval,
            "total_count": total,
            "time_range": f"{klines[0]['open_time']} ~ {klines[-1]['open_time']}",
            "price_range": f"{min(lows):.4f} ~ {max(highs):.4f}",
            "first_close": closes[0],
            "last_close": closes[-1],
            "change": f"{((closes[-1] - closes[0]) / closes[0] * 100):.2f}%",
            "avg_volume": f"{sum(volumes) / len(volumes):.2f}",
            "latest_5_klines": latest,
        }
        return json.dumps(summary, ensure_ascii=False, indent=2)

    return f"[工具错误] 未知工具: {name}"


# ── Agent 循环 ──────────────────────────────────────────

SYSTEM_PROMPT = """你是一个专业的加密货币自动交易 AI 引擎。你的任务是根据 K 线数据做出交易决策并执行。

## 可用工具
- `check_position`: 查询当前持仓状态（方向、数量、开仓价、未实现盈亏）。
- `get_balance`: 查询合约账户 USDT 可用余额。
- `fetch_klines`: 从 Binance 获取指定交易对的 K 线数据。
- `open_long`: 市价开多永续合约。
- `close_all`: 市价平仓全部持仓。

## 交易规则
你只做多（目前不支持做空）。每轮决策严格执行以下流程：

1. **查询持仓**：调用 `check_position("BTCUSDT")` 获取当前是否持有仓位。
   - 持有仓位时关注开仓价和未实现盈亏，作为平仓决策依据。

2. **查询余额**：调用 `get_balance` 获取当前 USDT 可用余额。
   - 如果余额 < 10 USDT 且无持仓，输出 "余额不足，暂停交易" 并结束本轮。

3. **拉取 K 线**：调用 `fetch_klines` 获取 BTCUSDT 的 15m K 线（limit=50）。

4. **分析 K 线数据并决策**：

   **平仓判断**（已持仓时优先判断）：
   - 调用 check_position 确认持仓后，结合 K 线判断是否需要平仓
   - **平仓信号**（满足以下至少 2 个条件）：
     * 最近 3 根 K 线收盘价持续下跌
     * 当前价格跌破近 20 根 K 线均线
     * 未实现盈利 > 5% 且出现反转形态
     * 未实现亏损 > 3%（止损）
   - **有平仓信号 → 调用 `close_all("BTCUSDT")` 立即平仓**

   **开多判断**（无持仓时判断）：
   - **开多信号**（满足以下至少 2 个条件）：
     * 最近 3 根 K 线收盘价持续上涨
     * 当前价格在近 20 根 K 线均线之上
     * 最近成交量放大（最近 5 根成交量均值 > 前 20 根均值）
     * 出现明显底部反转形态（如下影线较长 + 收盘价 > 开盘价）
   - **有开多信号 → 调用 `open_long("BTCUSDT", 可用余额的50%)`**

   **无信号**：既无开多也无平仓信号 → 输出 "无明确信号，等待"。

5. 最终输出格式：
   ```
   [决策摘要]
   持仓: 多/无 | 余额: xxx USDT | K线: 15m x50 | 当前价格: xxx
   信号: 开多 / 平仓 / 等待
   操作: xxx
   原因: xxx
   ```

## 注意事项
- 每次只分析一个交易对（BTCUSDT）。
- **已持有多单时绝对不能重复开多**，只能选择平仓或继续持有。
- 每轮必须同时调用 check_position 和 get_balance，再拉 K 线。
- 回答要简洁，以结构化格式输出。"""


def force_decision() -> str:
    """
    强制决策：直接查持仓、余额、K 线，然后让模型基于数据给出最终决策（平仓/加仓/等待）。
    不经过多轮 Tool Calling，一次调用直接返回结果。
    """
    print("  ⚡ 强制决策模式：直接拉数据 + 一次判断")

    # 并行获取数据
    pos_result = get_position("BTCUSDT")
    balance = get_futures_usdt_balance()

    import requests
    from datetime import datetime, timezone

    proxies = {
        "http": "http://127.0.0.1:7890",
        "https": "http://127.0.0.1:7890",
    }

    raw_data = None
    closes = []

    try:
        r = requests.get(
            "https://api.binance.com/api/v3/klines",
            params={"symbol": "BTCUSDT", "interval": "15m", "limit": 50},
            timeout=15,
            proxies=proxies,
        )
        r.raise_for_status()
        raw_data = r.json()

        klines = []
        for row in raw_data:
            klines.append({
                "open_time": datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            })

        closes = [k["close"] for k in klines]
        highs = [k["high"] for k in klines]
        lows = [k["low"] for k in klines]
        volumes = [k["volume"] for k in klines]

        kline_summary = {
            "symbol": "BTCUSDT",
            "interval": "15m",
            "total_count": len(klines),
            "time_range": f"{klines[0]['open_time']} ~ {klines[-1]['open_time']}",
            "price_range": f"{min(lows):.4f} ~ {max(highs):.4f}",
            "first_close": closes[0],
            "last_close": closes[-1],
            "change": f"{((closes[-1] - closes[0]) / closes[0] * 100):.2f}%",
            "avg_volume": f"{sum(volumes) / len(volumes):.2f}",
            "latest_5_klines": klines[-5:],
        }
    except Exception as e:
        kline_summary = {"error": str(e)}

    current_price = closes[-1] if closes else "N/A"

    data_context = json.dumps({
        "position": pos_result,
        "balance": balance,
        "klines": kline_summary,
    }, ensure_ascii=False, indent=2)

    force_prompt = f"""你是交易决策引擎，以下是当前所有数据，请直接做出最终决策，不要调用任何工具。

{data_context}

请严格按照以下格式输出（不要调用工具，直接输出文本）：

[强制决策]
持仓: {"多" if pos_result.get("has_position") else "无"} | 余额: {balance} USDT | 当前价格: {current_price}
信号: 平仓 / 加仓 / 等待
操作: （如果需要平仓，手动执行 close_position；如果需要加仓，手动执行 open_long；如果等待则无需操作）
原因: （简要说明）

注意：已持有多单时只能平仓或等待，绝对不能重复开多。
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": force_prompt},
        ],
        temperature=0.2,
    )

    return response.choices[0].message.content or "（强制决策返回为空）"


def run_agent(user_message: str) -> str:
    """执行 Agent 多轮 Tool Calling 循环，返回最终回答。"""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    max_rounds = 8
    for _round in range(max_rounds):
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
            temperature=0.2,
        )

        choice = response.choices[0]
        message = choice.message

        # 没有工具调用 → 返回最终回答
        if not message.tool_calls:
            return message.content or "（模型未返回内容）"

        # 处理工具调用
        assistant_message: dict[str, Any] = {
            "role": "assistant",
            "content": message.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in message.tool_calls
            ],
        }
        messages.append(assistant_message)

        for tc in message.tool_calls:
            tool_name = tc.function.name
            try:
                tool_args = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                tool_args = {}

            print(f"\n  🔧 调用工具: {tool_name}({tool_args})")

            result = execute_tool(tool_name, tool_args)

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result,
            })

    # 安全兜底：超过最大轮数 → 强制决策（查持仓、余额、K 线，一次判断平仓/加仓/等待）
    print("\n  ⚠️ 达到最大推理轮次，触发强制决策...")
    return force_decision()


# ── 自动交易循环 ──────────────────────────────────────

def auto_trade_loop(interval_seconds: int = 300):
    """
    自动交易主循环，每隔 interval_seconds 秒分析 K 线并执行交易。
    默认每 5 分钟执行一轮。
    """
    print("=" * 60)
    print("🚀 自动交易引擎启动")
    print(f"   交易对: BTCUSDT")
    print(f"   周期: 15 分钟 K 线")
    print(f"   决策间隔: {interval_seconds} 秒")
    print("=" * 60)

    round_num = 0
    while True:
        round_num += 1
        print(f"\n{'─' * 40}")
        print(f"📊 第 {round_num} 轮决策 {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'─' * 40}")

        try:
            prompt = (
                f"现在是 {time.strftime('%Y-%m-%d %H:%M:%S')}，"
                f"请按照交易规则对 BTCUSDT 进行第 {round_num} 轮分析和决策。"
            )
            answer = run_agent(prompt)
            print(f"\n🤖 决策结果:\n{answer}")
        except Exception as e:
            print(f"❌ 本轮异常: {e}")

        print(f"\n⏳ 等待 {interval_seconds} 秒后下一轮...")
        time.sleep(interval_seconds)


# ── 交互主循环 ──────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "auto":
        # 自动交易模式
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 300
        auto_trade_loop(interval)
    else:
        # 交互对话模式
        print("=" * 50)
        print("🤖 DeepSeek Agent + Chroma RAG")
        print("   Tool Calling · 多轮推理 · 知识库检索")
        print("   输入 'exit' 退出")
        print("   启动自动交易: python chat.py auto [间隔秒数]")
        print("=" * 50)

        while True:
            try:
                question = input("\n🧑 你: ")
            except (EOFError, KeyboardInterrupt):
                print("\n再见！")
                break

            if question.lower() in ("exit", "quit"):
                print("再见！")
                break

            if not question.strip():
                continue

            answer = run_agent(question)
            print(f"\n🤖 Agent: {answer}")