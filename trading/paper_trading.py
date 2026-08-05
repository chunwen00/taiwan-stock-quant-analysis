# -*- coding: utf-8 -*-
"""
trading/paper_trading.py
模擬交易模組：提供虛擬下單與帳戶管理，支援買入/賣出、庫存與損益計算，
並將帳戶狀態即時持久化至本地 JSON 檔（預設 data_store/portfolio.json）。
"""

from __future__ import annotations                        # 啟用延遲型別評估

import json                                                 # 匯入 json 讀寫帳戶資料
import os                                                   # 匯入 os 處理路徑
import sys                                                  # 匯入 sys 調整模組搜尋路徑
from datetime import date, datetime                         # 匯入日期型別
from typing import Any, Dict, List, Optional, Union         # 匯入型別註記

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))  # 將專案根目錄加入搜尋路徑

from config import DATA_DIR                                 # 匯入資料儲存目錄
from utils.helpers import safe_divide                         # 匯入安全除法工具

# --- 台股模擬交易預設參數 ---
DEFAULT_INITIAL_CASH = 1_000_000.0                          # 預設初始資金（新台幣）
COMMISSION_RATE = 0.001425                                  # 手續費率 0.1425%
TRANSACTION_TAX_RATE = 0.003                                # 證交稅率 0.3%（賣出時課徵）


class PaperPortfolio:                                       # 模擬交易帳戶類別
    """
    虛擬下單與帳戶管理：
      - 現金餘額、持股庫存（代號/股數/平均成本）、交易歷史
      - 買入扣現金加庫存；賣出扣庫存加現金並計算實現損益
      - 依最新市價更新帳戶淨值與未實現損益
      - 每次變動自動寫入 JSON，重啟後可還原進度
    """

    def __init__(                                            # 建構子
        self,
        initial_cash: float = DEFAULT_INITIAL_CASH,          # 初始資金
        storage_path: Optional[str] = None,                  # 持久化檔案路徑
    ):
        self.storage_path = storage_path or str(DATA_DIR / "portfolio.json")  # 預設存於 data_store
        self.initial_cash = float(initial_cash)              # 記錄初始資金（用於報酬率參考）
        self.cash = float(initial_cash)                      # 目前可用現金
        self.holdings: Dict[str, Dict[str, Any]] = {}       # 庫存：代號 -> {stock_id, shares, avg_cost}
        self.transactions: List[Dict[str, Any]] = []         # 交易歷史紀錄
        self.last_valuation: Optional[Dict[str, Any]] = None  # 最近一次淨值評估結果
        self._load()                                         # 若已有存檔則載入

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------

    def _to_dict(self) -> Dict[str, Any]:                   # 將帳戶狀態轉為可序列化字典
        """組裝完整帳戶快照，供 JSON 寫入。"""                 # 方法說明
        return {                                            # 回傳帳戶資料結構
            "initial_cash": self.initial_cash,              # 初始資金
            "cash": self.cash,                              # 目前現金
            "holdings": self.holdings,                      # 持股庫存
            "transactions": self.transactions,              # 交易歷史
            "last_valuation": self.last_valuation,          # 最近淨值評估
            "updated_at": datetime.now().isoformat(timespec="seconds"),  # 最後更新時間
        }

    def _save(self) -> None:                                # 寫入 JSON 檔
        """將帳戶狀態即時寫入本地 JSON。"""                   # 方法說明
        os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)  # 確保目錄存在
        with open(self.storage_path, "w", encoding="utf-8") as f:  # 開啟檔案
            json.dump(self._to_dict(), f, ensure_ascii=False, indent=2)  # 寫入 JSON

    def _load(self) -> None:                                # 從 JSON 載入
        """若存檔存在則還原帳戶進度；不存在或為空檔則維持新建狀態。"""  # 方法說明
        if not os.path.exists(self.storage_path):           # 若尚無存檔
            return                                          # 維持初始化狀態
        if os.path.getsize(self.storage_path) == 0:         # 若為空檔（尚未寫入）
            return                                          # 維持初始化狀態
        with open(self.storage_path, "r", encoding="utf-8") as f:  # 讀取檔案
            data = json.load(f)                             # 解析 JSON
        self.initial_cash = float(data.get("initial_cash", self.initial_cash))  # 還原初始資金
        self.cash = float(data.get("cash", self.cash))      # 還原現金
        self.holdings = data.get("holdings", {}) or {}      # 還原庫存
        self.transactions = data.get("transactions", []) or []  # 還原交易紀錄
        self.last_valuation = data.get("last_valuation")    # 還原最近淨值

    def reset(self, initial_cash: float = DEFAULT_INITIAL_CASH) -> None:
        """重置帳戶為初始狀態並覆寫存檔（用於重新開始模擬）。"""  # 方法說明
        self.initial_cash = float(initial_cash)             # 重設初始資金
        self.cash = float(initial_cash)                     # 重設現金
        self.holdings = {}                                  # 清空庫存
        self.transactions = []                              # 清空交易紀錄
        self.last_valuation = None                          # 清空淨值快照
        self._save()                                        # 寫入存檔

    # ------------------------------------------------------------------
    # 輔助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_date(value: Union[str, date, datetime]) -> str:  # 正規化日期字串
        """將日期轉為 YYYY-MM-DD 字串格式。"""                # 方法說明
        if isinstance(value, datetime):                     # 若為 datetime
            return value.date().isoformat()                 # 取日期部分
        if isinstance(value, date):                       # 若為 date
            return value.isoformat()                        # 直接格式化
        return str(value).strip()                           # 否則視為字串

    @staticmethod
    def _normalize_stock_id(stock_id: Union[str, int]) -> str:  # 正規化股票代號
        """將股票代號轉為純代號字串（去除空白）。"""            # 方法說明
        return str(stock_id).strip().split(".")[0]          # 去除後綴如 .TW

    def _calc_buy_cost(self, price: float, amount: int) -> Dict[str, float]:
        """計算買入所需總成本（含手續費）。"""                  # 方法說明
        gross = float(price) * int(amount)                  # 成交金額
        commission = round(gross * COMMISSION_RATE, 2)      # 手續費（四捨五入至分）
        total = round(gross + commission, 2)                # 總支出
        return {"gross": gross, "commission": commission, "total": total}  # 回傳明細

    def _calc_sell_proceeds(self, price: float, amount: int) -> Dict[str, float]:
        """計算賣出實收金額（扣除手續費與證交稅）。"""          # 方法說明
        gross = float(price) * int(amount)                  # 成交金額
        commission = round(gross * COMMISSION_RATE, 2)      # 手續費
        tax = round(gross * TRANSACTION_TAX_RATE, 2)      # 證交稅
        net = round(gross - commission - tax, 2)            # 實收現金
        return {"gross": gross, "commission": commission, "tax": tax, "net": net}  # 回傳明細

    def _update_holding_on_buy(self, stock_id: str, price: float, amount: int) -> None:
        """買入後更新庫存與加權平均成本。"""                    # 方法說明
        pos = self.holdings.get(stock_id)                   # 取得既有部位
        if pos is None:                                     # 若為新標的
            self.holdings[stock_id] = {                     # 建立新庫存
                "stock_id": stock_id,                       # 股票代號
                "shares": int(amount),                      # 持有股數
                "avg_cost": float(price),                   # 平均買入成本（成交價）
            }
            return                                          # 結束
        old_shares = int(pos["shares"])                     # 原持有股數
        old_avg = float(pos["avg_cost"])                    # 原平均成本
        new_shares = old_shares + int(amount)               # 新總股數
        new_avg = (old_shares * old_avg + int(amount) * float(price)) / new_shares  # 加權平均成本
        pos["shares"] = new_shares                          # 更新股數
        pos["avg_cost"] = round(new_avg, 4)                 # 更新平均成本

    def _update_holding_on_sell(self, stock_id: str, amount: int) -> None:
        """賣出後減少庫存；若清倉則移除該標的。"""              # 方法說明
        pos = self.holdings[stock_id]                       # 取得部位
        pos["shares"] = int(pos["shares"]) - int(amount)    # 扣減股數
        if pos["shares"] <= 0:                              # 若已無持股
            del self.holdings[stock_id]                     # 從庫存移除

    # ------------------------------------------------------------------
    # 下單與淨值
    # ------------------------------------------------------------------

    def buy_order(                                          # 買入委託
        self,
        stock_id: Union[str, int],                          # 股票代號
        price: float,                                       # 成交單價
        amount: int,                                        # 買入股數
        date: Union[str, date, datetime],                   # 交易日期
    ) -> Dict[str, Any]:
        """
        買入股票：確認現金足夠後扣款、增加庫存並記錄交易。
        amount 為股數（整數）；手續費預設 0.1425%。
        """
        if int(amount) <= 0:                                # 股數須為正
            raise ValueError("買入股數必須大於 0")
        if float(price) <= 0:                               # 價格須為正
            raise ValueError("買入價格必須大於 0")

        code = self._normalize_stock_id(stock_id)            # 正規化代號
        costs = self._calc_buy_cost(price, amount)          # 計算成本
        if self.cash < costs["total"]:                      # 現金不足
            raise ValueError(
                f"現金不足：需要 {costs['total']:.2f} 元，目前僅有 {self.cash:.2f} 元"
            )

        self.cash = round(self.cash - costs["total"], 2)    # 扣除現金
        self._update_holding_on_buy(code, price, amount)    # 更新庫存

        record = {                                          # 組裝交易紀錄
            "id": len(self.transactions) + 1,               # 流水號
            "side": "buy",                                  # 買入
            "stock_id": code,                               # 股票代號
            "date": self._normalize_date(date),           # 交易日期
            "price": float(price),                          # 成交單價
            "amount": int(amount),                          # 股數
            "gross": costs["gross"],                        # 成交金額
            "commission": costs["commission"],              # 手續費
            "tax": 0.0,                                     # 買入無證交稅
            "net_cash_flow": -costs["total"],               # 現金流出（負值）
            "realized_pnl": 0.0,                            # 買入無實現損益
        }
        self.transactions.append(record)                    # 寫入歷史
        self._save()                                        # 持久化
        return record                                       # 回傳該筆交易

    def sell_order(                                         # 賣出委託
        self,
        stock_id: Union[str, int],                          # 股票代號
        price: float,                                       # 成交單價
        amount: int,                                        # 賣出股數
        date: Union[str, date, datetime],                   # 交易日期
    ) -> Dict[str, Any]:
        """
        賣出股票：確認庫存足夠後減倉、入帳現金（扣手續費與證交稅），
        並計算該筆實現損益。
        """
        if int(amount) <= 0:                                # 股數須為正
            raise ValueError("賣出股數必須大於 0")
        if float(price) <= 0:                               # 價格須為正
            raise ValueError("賣出價格必須大於 0")

        code = self._normalize_stock_id(stock_id)            # 正規化代號
        pos = self.holdings.get(code)                       # 查詢庫存
        if pos is None or int(pos["shares"]) < int(amount):  # 庫存不足
            held = 0 if pos is None else int(pos["shares"])  # 目前持有股數
            raise ValueError(f"庫存不足：欲賣 {amount} 股，目前僅持有 {held} 股")

        proceeds = self._calc_sell_proceeds(price, amount)  # 計算實收
        cost_basis = float(pos["avg_cost"]) * int(amount)   # 賣出部位的原始成本
        realized_pnl = round(proceeds["net"] - cost_basis, 2)  # 實現損益

        self.cash = round(self.cash + proceeds["net"], 2)   # 增加現金
        self._update_holding_on_sell(code, amount)          # 更新庫存

        record = {                                          # 組裝交易紀錄
            "id": len(self.transactions) + 1,               # 流水號
            "side": "sell",                                 # 賣出
            "stock_id": code,                               # 股票代號
            "date": self._normalize_date(date),           # 交易日期
            "price": float(price),                          # 成交單價
            "amount": int(amount),                          # 股數
            "gross": proceeds["gross"],                     # 成交金額
            "commission": proceeds["commission"],           # 手續費
            "tax": proceeds["tax"],                         # 證交稅
            "net_cash_flow": proceeds["net"],               # 現金流入
            "realized_pnl": realized_pnl,                   # 實現損益
            "cost_basis": round(cost_basis, 2),             # 對應成本
        }
        self.transactions.append(record)                    # 寫入歷史
        self._save()                                        # 持久化
        return record                                       # 回傳該筆交易

    def update_portfolio_value(                             # 更新帳戶淨值
        self,
        current_prices: Dict[Union[str, int], float],        # 各股最新市價
    ) -> Dict[str, Any]:
        """
        依最新市價計算帳戶總資產（現金 + 持股市值）、
        持股成本與未實現損益（金額與百分比）。
        """
        normalized_prices = {                               # 正規化市價字典鍵
            self._normalize_stock_id(k): float(v) for k, v in current_prices.items()
        }

        positions = []                                      # 各部位明細
        market_value = 0.0                                  # 持股總市值
        cost_basis = 0.0                                    # 持股總成本

        for code, pos in self.holdings.items():             # 逐一計算持股
            shares = int(pos["shares"])                     # 持有股數
            avg_cost = float(pos["avg_cost"])              # 平均成本
            price = normalized_prices.get(code)            # 查詢市價
            if price is None:                               # 若無市價
                price = avg_cost                            # 退用成本價估算
            mv = shares * float(price)                      # 該部位市值
            cb = shares * avg_cost                          # 該部位成本
            unrealized = mv - cb                            # 未實現損益
            market_value += mv                              # 累加市值
            cost_basis += cb                                # 累加成本
            positions.append({                              # 記錄部位明細
                "stock_id": code,                           # 代號
                "shares": shares,                           # 股數
                "avg_cost": avg_cost,                       # 平均成本
                "current_price": float(price),              # 最新市價
                "market_value": round(mv, 2),               # 市值
                "cost_basis": round(cb, 2),                 # 成本
                "unrealized_pnl": round(unrealized, 2),     # 未實現損益
                "unrealized_pnl_pct": round(safe_divide(unrealized, cb), 4),  # 未實現損益率
            })

        unrealized_pnl = market_value - cost_basis          # 總未實現損益
        total_assets = self.cash + market_value             # 帳戶總資產
        total_return = total_assets - self.initial_cash     # 相對初始資金的總損益
        valuation = {                                       # 組裝淨值快照
            "cash": round(self.cash, 2),                    # 現金
            "market_value": round(market_value, 2),         # 持股市值
            "cost_basis": round(cost_basis, 2),             # 持股成本
            "total_assets": round(total_assets, 2),         # 總資產
            "unrealized_pnl": round(unrealized_pnl, 2),   # 未實現損益
            "unrealized_pnl_pct": round(safe_divide(unrealized_pnl, cost_basis), 4),  # 未實現損益率
            "total_return": round(total_return, 2),         # 總損益（含已實現+未實現）
            "total_return_pct": round(safe_divide(total_return, self.initial_cash), 4),  # 總報酬率
            "positions": positions,                         # 各部位明細
            "updated_at": datetime.now().isoformat(timespec="seconds"),  # 評估時間
        }
        self.last_valuation = valuation                     # 快取最近評估
        self._save()                                        # 寫入存檔
        return valuation                                    # 回傳淨值資訊

    # ------------------------------------------------------------------
    # 查詢介面
    # ------------------------------------------------------------------

    def get_cash(self) -> float:                            # 取得目前現金
        """回傳目前可用現金餘額。"""                          # 方法說明
        return self.cash                                   # 回傳現金

    def get_holdings(self) -> List[Dict[str, Any]]:         # 取得庫存清單
        """回傳持股清單（列表形式，方便表格顯示）。"""          # 方法說明
        return list(self.holdings.values())                 # 轉為列表

    def get_transactions(self) -> List[Dict[str, Any]]:    # 取得交易歷史
        """回傳所有交易紀錄（依時間順序）。"""                  # 方法說明
        return list(self.transactions)                      # 回傳副本列表

    def get_summary(self) -> Dict[str, Any]:                # 取得帳戶摘要
        """回傳帳戶現金、庫存筆數、交易筆數等摘要。"""          # 方法說明
        return {                                            # 組裝摘要
            "initial_cash": self.initial_cash,              # 初始資金
            "cash": self.cash,                              # 目前現金
            "holding_count": len(self.holdings),            # 持股檔數
            "transaction_count": len(self.transactions),    # 交易筆數
            "last_valuation": self.last_valuation,          # 最近淨值（可能為 None）
        }


if __name__ == "__main__":                                # 直接執行時的簡易示範
    import tempfile                                       # 匯入 tempfile 建立暫存路徑

    with tempfile.TemporaryDirectory() as tmp:              # 使用暫存目錄避免污染正式存檔
        path = os.path.join(tmp, "demo_portfolio.json")   # 示範用 JSON 路徑
        pf = PaperPortfolio(initial_cash=1_000_000, storage_path=path)  # 建立帳戶
        pf.buy_order("2330", 500, 100, "2025-01-02")      # 買入台積電 100 股
        pf.sell_order("2330", 550, 50, "2025-02-01")      # 賣出 50 股
        val = pf.update_portfolio_value({"2330": 560})    # 以市價 560 更新淨值
        print("=== 模擬帳戶示範 ===")                      # 標題
        print(pf.get_summary())                             # 印出摘要
        print(val)                                          # 印出淨值
