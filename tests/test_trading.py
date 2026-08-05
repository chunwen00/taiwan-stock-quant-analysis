# -*- coding: utf-8 -*-
"""
tests/test_trading.py
針對 trading/paper_trading.py 的單元測試，驗證模擬下單、庫存與 JSON 持久化。
"""

import json                                                  # 匯入 json 驗證存檔內容
import os                                                    # 匯入 os 處理路徑
import sys                                                   # 匯入 sys 調整搜尋路徑
import tempfile                                              # 匯入 tempfile 建立隔離存檔

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))  # 將專案根目錄加入搜尋路徑

from trading.paper_trading import (                          # 匯入待測類別與常數
    PaperPortfolio,
    DEFAULT_INITIAL_CASH,
    COMMISSION_RATE,
    TRANSACTION_TAX_RATE,
)


def _cleanup(path: str) -> None:                            # 安全刪除暫存檔
    """刪除測試用 JSON 檔；檔案不存在時略過（Windows 相容）。"""  # 輔助函式
    try:                                                    # 嘗試刪除
        os.unlink(path)                                     # 刪除檔案
    except FileNotFoundError:                               # 若已不存在
        pass                                                # 略過


def _temp_portfolio(cash: float = DEFAULT_INITIAL_CASH) -> tuple:
    """建立使用暫存 JSON 的 PaperPortfolio，回傳 (實例, 檔案路徑)。"""  # 輔助函式
    fd, path = tempfile.mkstemp(suffix=".json")              # 建立尚未存在的暫存路徑
    os.close(fd)                                             # 關閉控制代碼
    os.unlink(path)                                          # 刪除空檔，讓帳戶從全新狀態開始
    pf = PaperPortfolio(initial_cash=cash, storage_path=path)  # 建立帳戶
    return pf, path                                          # 回傳實例與路徑


def test_init_default_cash_and_empty_holdings():             # 測試初始化
    pf, path = _temp_portfolio()                            # 建立帳戶
    try:                                                    # 保護性清理
        assert pf.get_cash() == DEFAULT_INITIAL_CASH       # 預設現金 100 萬
        assert pf.get_holdings() == []                      # 庫存為空
        assert pf.get_transactions() == []                  # 無交易紀錄
        assert os.path.exists(path) is False                # 尚未下單前不一定有檔案
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


def test_buy_order_deducts_cash_and_updates_holdings():     # 測試買入
    pf, path = _temp_portfolio(1_000_000)                   # 建立帳戶
    try:                                                    # 保護性清理
        rec = pf.buy_order("2330", 500, 100, "2025-01-02")  # 買入 100 股 @500
        gross = 500 * 100                                   # 成交金額
        commission = round(gross * COMMISSION_RATE, 2)      # 手續費
        total = gross + commission                          # 總支出

        assert rec["side"] == "buy"                         # 為買入紀錄
        assert rec["commission"] == commission              # 手續費正確
        assert pf.get_cash() == round(1_000_000 - total, 2)  # 現金已扣除
        holdings = pf.get_holdings()                      # 取得庫存
        assert len(holdings) == 1                           # 一檔持股
        assert holdings[0]["stock_id"] == "2330"            # 代號正確
        assert holdings[0]["shares"] == 100                 # 股數正確
        assert holdings[0]["avg_cost"] == 500               # 平均成本為成交價
        assert os.path.exists(path)                         # 已寫入 JSON
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


def test_buy_order_rejects_insufficient_cash():             # 測試現金不足
    pf, path = _temp_portfolio(10_000)                      # 僅 1 萬現金
    try:                                                    # 保護性清理
        try:                                                # 預期拋錯
            pf.buy_order("2330", 500, 100, "2025-01-02")   # 應失敗
            assert False, "應拋出現金不足錯誤"               # 不應執行到這裡
        except ValueError as e:                             # 捕捉錯誤
            assert "現金不足" in str(e)                     # 錯誤訊息正確
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


def test_sell_order_updates_cash_and_realized_pnl():        # 測試賣出與實現損益
    pf, path = _temp_portfolio(1_000_000)                   # 建立帳戶
    try:                                                    # 保護性清理
        pf.buy_order("2330", 500, 100, "2025-01-02")        # 先買 100 股
        cash_after_buy = pf.get_cash()                      # 記錄買入後現金
        rec = pf.sell_order("2330", 550, 50, "2025-02-01")  # 賣出 50 股 @550

        gross = 550 * 50                                    # 賣出金額
        commission = round(gross * COMMISSION_RATE, 2)      # 手續費
        tax = round(gross * TRANSACTION_TAX_RATE, 2)        # 證交稅
        net = round(gross - commission - tax, 2)              # 實收
        cost_basis = 500 * 50                               # 對應成本

        assert rec["side"] == "sell"                        # 為賣出紀錄
        assert rec["tax"] == tax                            # 證交稅正確
        assert rec["realized_pnl"] == round(net - cost_basis, 2)  # 實現損益正確
        assert pf.get_cash() == round(cash_after_buy + net, 2)  # 現金增加
        assert pf.get_holdings()[0]["shares"] == 50         # 剩餘 50 股
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


def test_sell_order_rejects_insufficient_shares():          # 測試庫存不足
    pf, path = _temp_portfolio(1_000_000)                   # 建立帳戶
    try:                                                    # 保護性清理
        pf.buy_order("2330", 500, 10, "2025-01-02")         # 僅買 10 股
        try:                                                # 預期拋錯
            pf.sell_order("2330", 550, 20, "2025-02-01")    # 賣 20 股應失敗
            assert False, "應拋出庫存不足錯誤"               # 不應執行到這裡
        except ValueError as e:                             # 捕捉錯誤
            assert "庫存不足" in str(e)                     # 錯誤訊息正確
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


def test_update_portfolio_value():                          # 測試淨值更新
    pf, path = _temp_portfolio(1_000_000)                   # 建立帳戶
    try:                                                    # 保護性清理
        pf.buy_order("2330", 500, 100, "2025-01-02")        # 買入 100 股
        val = pf.update_portfolio_value({"2330": 600})      # 市價 600 更新淨值

        assert val["market_value"] == 60_000                  # 持股市值
        assert val["cost_basis"] == 50_000                    # 持股成本
        assert val["unrealized_pnl"] == 10_000                # 未實現損益
        assert val["unrealized_pnl_pct"] == 0.2               # 未實現損益率 20%
        assert val["total_assets"] == round(pf.get_cash() + 60_000, 2)  # 總資產
        assert pf.get_summary()["last_valuation"] is not None  # 摘要含淨值
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


def test_persistence_reload():                              # 測試重啟後還原
    pf, path = _temp_portfolio(1_000_000)                   # 建立帳戶
    try:                                                    # 保護性清理
        pf.buy_order("2317", 100, 200, "2025-03-01")        # 買入鴻海
        pf.sell_order("2317", 110, 50, "2025-03-15")        # 賣出一半
        cash = pf.get_cash()                                # 記錄現金
        shares = pf.get_holdings()[0]["shares"]             # 記錄股數
        tx_count = len(pf.get_transactions())               # 記錄交易筆數

        pf2 = PaperPortfolio(storage_path=path)             # 重新載入同一檔案
        assert pf2.get_cash() == cash                         # 現金還原
        assert pf2.get_holdings()[0]["shares"] == shares      # 股數還原
        assert len(pf2.get_transactions()) == tx_count        # 交易筆數還原

        with open(path, "r", encoding="utf-8") as f:         # 讀取 JSON
            data = json.load(f)                               # 解析
        assert "holdings" in data                             # 含庫存
        assert "transactions" in data                       # 含交易紀錄
    finally:                                                # 清理
        _cleanup(path)                                      # 刪除暫存檔


if __name__ == "__main__":                                  # 直接執行時跑全部測試
    test_init_default_cash_and_empty_holdings()             # 執行測試 1
    test_buy_order_deducts_cash_and_updates_holdings()      # 執行測試 2
    test_buy_order_rejects_insufficient_cash()              # 執行測試 3
    test_sell_order_updates_cash_and_realized_pnl()         # 執行測試 4
    test_sell_order_rejects_insufficient_shares()           # 執行測試 5
    test_update_portfolio_value()                           # 執行測試 6
    test_persistence_reload()                               # 執行測試 7
    print("[PASS] trading tests passed")                    # 全部通過
