# -*- coding: utf-8 -*-
"""strategies 套件：交易策略評估與績效診斷。"""  # 套件說明

from .trade_evaluator import (                           # 匯出交易績效評估相關
    evaluate_trade_performance,                          # 主函式：AI 交易績效診斷
    compute_trade_stats,                                 # 交易統計指標計算
    SYSTEM_PROMPT,                                       # 系統角色提示詞
)

__all__ = [                                              # 定義對外公開名稱
    "evaluate_trade_performance",
    "compute_trade_stats",
    "SYSTEM_PROMPT",
]
