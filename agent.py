import time
import hmac
import hashlib
import requests
from urllib.parse import urlencode


API_KEY = "PZKbTlFcCDiUXH00JBaANVzThLzDnNIMxfH64oZmKOzzBs99gPPlV3zFCjuANTqL"
SECRET_KEY = "vhYJwDspBmszGPxIgZInZqi4u4R2mlYKiQk6ok9ll8EugRLYanBnStPL7UaVi5L2"

BASE_URL = "https://demo-api.binance.com"
FUTURES_BASE_URL = "https://testnet.binancefuture.com"

PROXIES = {
    "http": "http://127.0.0.1:7890",
    "https": "http://127.0.0.1:7890",
}

def get_timestamp_offset() -> int:
    local_before = int(time.time() * 1000)

    response = requests.get(
        f"{BASE_URL}/api/v3/time",
        timeout=10,
    )
    response.raise_for_status()

    local_after = int(time.time() * 1000)
    server_time = response.json()["serverTime"]

    # 使用请求前后时间的中点，减少网络延迟造成的误差
    local_midpoint = (local_before + local_after) // 2

    offset = server_time - local_midpoint

    return offset


TIME_OFFSET = get_timestamp_offset()


def current_binance_timestamp() -> int:
    return int(time.time() * 1000) + TIME_OFFSET

def create_signature(params: dict) -> str:
    """
    使用 Secret Key 对请求参数进行 HMAC SHA256 签名
    """
    query_string = urlencode(params)

    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


def get_account_balance():
    endpoint = "/api/v3/account"

    params = {
        "timestamp": current_binance_timestamp(),
        "recvWindow": 10000,
    }

    params["signature"] = create_signature(params)

    headers = {
        "X-MBX-APIKEY": API_KEY
    }

    response = requests.get(
        BASE_URL + endpoint,
        params=params,
        headers=headers,
        timeout=10,
        proxies=PROXIES,
    )

    response.raise_for_status()

    account = response.json()

    for balance in account["balances"]:
        free = float(balance["free"])
        locked = float(balance["locked"])

        if free > 0 or locked > 0:
            print(
                f'{balance["asset"]}: '
                f'可用={balance["free"]}, '
                f'冻结={balance["locked"]}'
            )

def get_futures_balance():
    """
    查询 USDT 永续合约账户可用余额，只显示 USDT。
    """
    endpoint = "/fapi/v2/balance"

    params = {
        "timestamp": current_binance_timestamp(),
        "recvWindow": 10000,
    }

    params["signature"] = create_signature(params)

    headers = {
        "X-MBX-APIKEY": API_KEY
    }

    response = requests.get(
        FUTURES_BASE_URL + endpoint,
        params=params,
        headers=headers,
        timeout=10,
        proxies=PROXIES,
    )

    response.raise_for_status()

    balances = response.json()

    for balance in balances:
        if balance["asset"] == "USDT":
            print(f'USDT 可用余额: {balance["availableBalance"]}')
            break


def get_futures_usdt_balance() -> float:
    """返回合约账户 USDT 可用余额（数值）。"""
    endpoint = "/fapi/v2/balance"

    params = {
        "timestamp": current_binance_timestamp(),
        "recvWindow": 10000,
    }
    params["signature"] = create_signature(params)

    response = requests.get(
        FUTURES_BASE_URL + endpoint,
        params=params,
        headers={"X-MBX-APIKEY": API_KEY},
        timeout=10,
        proxies=PROXIES,
    )
    response.raise_for_status()

    balances = response.json()
    for balance in balances:
        if balance["asset"] == "USDT":
            return float(balance["availableBalance"])

    return 0.0


def open_long_position(symbol: str, usdt_amount: float) -> dict:
    """
    使用指定数量的 USDT 保证金市价开多永续合约。

    symbol: 交易对，如 'BTCUSDT'、'ETHUSDT'
    usdt_amount: USDT 保证金金额
    """

    if usdt_amount <= 0:
        raise ValueError("开仓金额必须大于 0")

    # 1. 获取当前价格
    price_response = requests.get(
        f"{FUTURES_BASE_URL}/fapi/v1/ticker/price",
        params={"symbol": symbol},
        timeout=10,
        proxies=PROXIES,
    )
    price_response.raise_for_status()
    current_price = float(price_response.json()["price"])

    # 2. 计算数量
    quantity = usdt_amount / current_price

    if quantity < 0.001:
        raise ValueError(
            f"计算出的数量 {quantity:.6f} 低于最小下单量 0.001，"
            f"请增加 USDT 金额（当前价格: {current_price}）"
        )

    quantity_str = format(quantity, ".3f")

    params = {
        "symbol": symbol,
        "side": "BUY",
        "type": "MARKET",
        "quantity": quantity_str,
        "newOrderRespType": "FULL",
        "recvWindow": 10000,
        "timestamp": current_binance_timestamp(),
    }

    params["signature"] = create_signature(params)

    response = requests.post(
        f"{FUTURES_BASE_URL}/fapi/v1/order",
        params=params,
        headers={"X-MBX-APIKEY": API_KEY},
        timeout=15,
        proxies=PROXIES,
    )

    print("状态码:", response.status_code)
    print("下单响应:", response.text)

    try:
        result = response.json()
    except ValueError:
        response.raise_for_status()
        raise RuntimeError("币安返回了无法解析的响应")

    if not response.ok:
        raise RuntimeError(
            f'开多失败：code={result.get("code")}, '
            f'msg={result.get("msg")}'
        )

    return result


def get_position(symbol: str) -> dict:
    """
    查询指定交易对的当前持仓信息。

    symbol: 交易对，如 'BTCUSDT'、'ETHUSDT'
    返回: 包含持仓数量、方向、未实现盈亏等信息的字典
    """
    params = {
        "symbol": symbol,
        "timestamp": current_binance_timestamp(),
        "recvWindow": 10000,
    }
    params["signature"] = create_signature(params)

    response = requests.get(
        f"{FUTURES_BASE_URL}/fapi/v2/positionRisk",
        params=params,
        headers={"X-MBX-APIKEY": API_KEY},
        timeout=10,
        proxies=PROXIES,
    )
    response.raise_for_status()
    positions = response.json()

    # 找该 symbol 的持仓
    for pos in positions:
        if pos["symbol"] == symbol:
            amt = float(pos.get("positionAmt", 0))
            entry_price = float(pos.get("entryPrice", 0))
            unrealized_pnl = float(pos.get("unRealizedProfit", 0))

            if amt == 0:
                return {
                    "has_position": False,
                    "symbol": symbol,
                    "message": "当前无持仓",
                }

            direction = "多" if amt > 0 else "空"
            return {
                "has_position": True,
                "symbol": symbol,
                "direction": direction,
                "quantity": abs(amt),
                "entry_price": entry_price,
                "unrealized_pnl": unrealized_pnl,
                "message": f"持{direction}单 {abs(amt)} 张, 开仓价 {entry_price}, 未实现盈亏 {unrealized_pnl} USDT",
            }

    return {"has_position": False, "symbol": symbol, "message": "无持仓"}


def close_position(symbol: str) -> dict:
    """
    市价平仓指定交易对的当前持仓。

    symbol: 交易对，如 'BTCUSDT'、'ETHUSDT'
    """
    position = get_position(symbol)

    if not position["has_position"]:
        return {"message": f"{symbol} 当前无持仓，无需平仓"}

    position_amt = position["quantity"]
    # 多单→卖出, 空单→买入
    side = "SELL" if position["direction"] == "多" else "BUY"
    quantity_str = format(position_amt, ".3f")

    order_params = {
        "symbol": symbol,
        "side": side,
        "type": "MARKET",
        "quantity": quantity_str,
        "newOrderRespType": "FULL",
        "recvWindow": 10000,
        "timestamp": current_binance_timestamp(),
    }
    order_params["signature"] = create_signature(order_params)

    response = requests.post(
        f"{FUTURES_BASE_URL}/fapi/v1/order",
        params=order_params,
        headers={"X-MBX-APIKEY": API_KEY},
        timeout=15,
        proxies=PROXIES,
    )

    print("平仓状态码:", response.status_code)
    print("平仓响应:", response.text)

    try:
        result = response.json()
    except ValueError:
        response.raise_for_status()
        raise RuntimeError("币安返回了无法解析的响应")

    if not response.ok:
        raise RuntimeError(
            f'平仓失败：code={result.get("code")}, '
            f'msg={result.get("msg")}'
        )

    return result


def buy_btc_by_usdt(usdt_amount: float) -> dict:
    """
    使用指定数量的 USDT 保证金市价做多 BTC 永续合约。

    示例：
        buy_btc_by_usdt(20)
        表示使用约 20 USDT 保证金买入 BTC 永续合约（做多）。
    """
    return open_long_position("BTCUSDT", usdt_amount)


if __name__ == "__main__":
    
    print("下单前合约余额：")
    get_futures_balance()

    order = buy_btc_by_usdt(200)

    print("订单编号:", order.get("orderId"))
    print("交易对:", order.get("symbol"))
    print("订单状态:", order.get("status"))
    print("成交 BTC:", order.get("executedQty"))
    print("花费 USDT:", order.get("cummulativeQuoteQty"))

    print("下单后合约余额：")
    get_futures_balance()
