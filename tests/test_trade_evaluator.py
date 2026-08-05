# -*- coding: utf-8 -*-
"""
tests/test_trade_evaluator.py
針對 strategies/trade_evaluator.py 的單元測試（無 API 金鑰情境）。
"""

import os                                                  # 匯入 os 處理路徑
import sys                                                 # 匯入 sys 調整搜尋路徑

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))  # 將專案根目錄加入搜尋路徑

from strategies.trade_evaluator import (                   # 匯入待測模組
    evaluate_trade_performance,
    compute_trade_stats,
    build_evaluation_prompt,
    SYSTEM_PROMPT,
)


def _sample_trades():                                      # 範例交易紀錄
    return [
        {"side": "buy", "stock_id": "2330", "date": "2025-01-02", "price": 500, "amount": 100,
         "commission": 71.25, "tax": 0, "realized_pnl": 0},
        {"side": "sell", "stock_id": "2330", "date": "2025-02-01", "price": 550, "amount": 50,
         "commission": 39.19, "tax": 82.5, "realized_pnl": 2428.06},
        {"side": "buy", "stock_id": "2317", "date": "2025-02-10", "price": 100, "amount": 500,
         "commission": 71.25, "tax": 0, "realized_pnl": 0},
        {"side": "sell", "stock_id": "2317", "date": "2025-03-01", "price": 95, "amount": 500,
         "commission": 67.69, "tax": 142.5, "realized_pnl": -2610.19},
    ]


def _sample_summary():                                     # 範例帳戶摘要
    return {
        "initial_cash": 1_000_000,
        "cash": 400_000,
        "holding_count": 1,
        "transaction_count": 4,
        "last_valuation": {
            "total_assets": 1_010_000,
            "total_return": 10_000,
            "total_return_pct": 0.01,
            "unrealized_pnl": 5_000,
            "unrealized_pnl_pct": 0.05,
        },
    }


def test_compute_trade_stats():                            # 測試統計計算
    stats = compute_trade_stats(_sample_trades(), _sample_summary())  # 計算指標
    assert stats["trade_count"] == 4                      # 共 4 筆
    assert stats["buy_count"] == 2                          # 2 買
    assert stats["sell_count"] == 2                         # 2 賣
    assert stats["win_count"] == 1                          # 1 勝
    assert stats["loss_count"] == 1                         # 1 敗
    assert stats["win_rate"] == 0.5                         # 勝率 50%
    assert stats["total_realized_pnl"] == round(2428.06 - 2610.19, 2)  # 累計實現損益


def test_build_evaluation_prompt():                        # 測試提示詞組裝
    prompt = build_evaluation_prompt(_sample_trades(), _sample_summary())  # 組裝
    assert "勝率" in prompt                                 # 含勝率
    assert "2330" in prompt                                 # 含交易代號
    assert "帳戶總資產" in prompt                            # 含帳戶資訊


def test_rule_based_report_markdown():                     # 測試本地 Markdown 報告
    report = evaluate_trade_performance(                    # 強制本地模式
        _sample_trades(), _sample_summary(), api_key=""
    )
    assert report.startswith("# AI 交易績效診斷與優化報告")   # 標題正確
    assert "## 二、勝率與賺賠比分析" in report               # 含勝率章節
    assert "## 四、具體優化建議" in report                   # 含建議章節
    assert "50.0%" in report or "50.00%" in report          # 含勝率數字


def test_empty_trades_report():                            # 測試空交易紀錄
    report = evaluate_trade_performance([], {"initial_cash": 1_000_000, "cash": 1_000_000}, api_key="")  # 空紀錄
    assert "尚無交易紀錄" in report                          # 提示無資料


def test_system_prompt_role():                             # 測試系統提示詞角色
    assert "風控主管" in SYSTEM_PROMPT                       # 含風控角色
    assert "交易心理" in SYSTEM_PROMPT                       # 含心理導師角色


if __name__ == "__main__":                                 # 直接執行
    test_compute_trade_stats()                             # 測試 1
    test_build_evaluation_prompt()                         # 測試 2
    test_rule_based_report_markdown()                      # 測試 3
    test_empty_trades_report()                             # 測試 4
    test_system_prompt_role()                              # 測試 5
    print("[PASS] trade_evaluator tests passed")           # 全部通過
