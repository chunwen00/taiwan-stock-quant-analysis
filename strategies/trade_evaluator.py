# -*- coding: utf-8 -*-
"""
strategies/trade_evaluator.py
虛擬交易績效診斷：利用 OpenAI 檢視交易紀錄與帳戶狀況，
產出繁體中文 Markdown 格式的「AI 交易績效診斷與優化報告」。

無 API 金鑰或呼叫失敗時，退回本地規則式診斷報告（同為 Markdown）。
"""

from __future__ import annotations                        # 啟用延遲型別評估

import os                                                 # 匯入 os 處理路徑
import sys                                                # 匯入 sys 調整搜尋路徑
from datetime import datetime                             # 匯入 datetime 計算交易間隔
from typing import Any, Dict, List, Optional, Union       # 匯入型別註記

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))  # 將專案根目錄加入搜尋路徑

from config import settings                               # 匯入全域設定（API 金鑰、模型）
from utils.helpers import format_number, safe_divide      # 匯入格式化與安全除法


# =====================================================================
# System Prompt：對沖基金風控主管 × 交易心理導師
# =====================================================================

SYSTEM_PROMPT = """\
你是一位頂尖對沖基金的風控主管，同時也是資深的交易心理導師，專精台股（TWSE / TPEx）
模擬交易與實盤績效診斷。你的任務是檢視使用者提供的「虛擬交易紀錄」與「帳戶總資產狀況」，
產出客觀、可執行的績效診斷與優化建議。

診斷重點（必須涵蓋）：
1. 交易頻率：是否過度頻繁交易？手續費與稅負是否侵蝕獲利？
2. 停損紀律：是否放任虧損擴大、未適時出場？
3. 獲利了結：是否過早獲利了結，導致賺賠比失衡？
4. 勝率與賺賠比：綜合評估並提出具體改善方向（例如提高勝率、拉大平均獲利/縮小平均虧損）。
5. 部位管理：單筆部位是否過大？現金水位是否合理？
6. 交易心理：從行為模式推論可能的情緒化交易（追高殺低、報復性加碼等）。

輸出要求：
- 以繁體中文撰寫，使用 Markdown 格式。
- 報告標題必須為：# AI 交易績效診斷與優化報告
- 建議章節結構：
  ## 一、績效摘要
  ## 二、勝率與賺賠比分析
  ## 三、交易行為診斷（頻率 / 停損 / 獲利了結）
  ## 四、具體優化建議（條列 3~6 點，可執行）
  ## 五、風險提醒
- 數字請引用使用者提供的統計，勿憑空捏造未提供的數據。
- 語氣專業、直接，避免空泛鼓勵；本報告僅供教育與覆盤參考，不構成投資要約。
"""


# =====================================================================
# 交易統計（供 Prompt 與本地備援共用）
# =====================================================================

def _parse_date(value: str) -> Optional[datetime]:        # 解析日期字串
    """將 YYYY-MM-DD 字串轉為 datetime；失敗回傳 None。"""  # 函式說明
    try:                                                  # 嘗試解析
        return datetime.strptime(str(value)[:10], "%Y-%m-%d")  # 取前 10 字元
    except (TypeError, ValueError):                       # 格式錯誤
        return None                                       # 回傳 None


def compute_trade_stats(                                  # 計算交易統計指標
    trade_history: List[Dict[str, Any]],
    portfolio_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """
    從虛擬交易紀錄與帳戶摘要計算勝率、賺賠比、交易頻率等指標，
    供 AI Prompt 與本地備援報告使用。
    """
    trades = list(trade_history or [])                    # 交易紀錄（防 None）
    buys = [t for t in trades if t.get("side") == "buy"]  # 買入筆數
    sells = [t for t in trades if t.get("side") == "sell"]  # 賣出筆數

    realized = [float(t.get("realized_pnl", 0) or 0) for t in sells]  # 各筆實現損益
    wins = [p for p in realized if p > 0]                 # 獲利平倉
    losses = [p for p in realized if p < 0]                 # 虧損平倉
    breakeven = [p for p in realized if p == 0]            # 搶平倉

    win_count = len(wins)                                 # 獲利次數
    loss_count = len(losses)                              # 虧損次數
    closed_count = len(realized)                          # 已平倉次數
    win_rate = safe_divide(win_count, closed_count)       # 勝率（小數）

    avg_win = sum(wins) / len(wins) if wins else 0.0      # 平均獲利
    avg_loss = sum(losses) / len(losses) if losses else 0.0  # 平均虧損（負值）
    profit_loss_ratio = safe_divide(abs(avg_win), abs(avg_loss)) if avg_loss else 0.0  # 賺賠比

    total_realized = round(sum(realized), 2)              # 累計實現損益
    total_commission = round(sum(float(t.get("commission", 0) or 0) for t in trades), 2)  # 總手續費
    total_tax = round(sum(float(t.get("tax", 0) or 0) for t in trades), 2)  # 總證交稅

    dates = sorted(                                      # 排序後的交易日期
        d for d in (_parse_date(t.get("date", "")) for t in trades) if d
    )
    span_days = (dates[-1] - dates[0]).days if len(dates) >= 2 else 0  # 交易跨度（天）
    trades_per_week = safe_divide(len(trades), max(span_days / 7, 1)) if trades else 0.0  # 每週交易次數

    initial_cash = float(portfolio_summary.get("initial_cash", 0) or 0)  # 初始資金
    cash = float(portfolio_summary.get("cash", 0) or 0)   # 目前現金
    valuation = portfolio_summary.get("last_valuation") or {}  # 最近淨值評估
    total_assets = float(valuation.get("total_assets", cash) or cash)  # 總資產
    total_return = float(valuation.get("total_return", total_assets - initial_cash) or 0)  # 總損益
    total_return_pct = float(valuation.get("total_return_pct", safe_divide(total_return, initial_cash)) or 0)  # 總報酬率
    unrealized_pnl = float(valuation.get("unrealized_pnl", 0) or 0)  # 未實現損益
    unrealized_pnl_pct = float(valuation.get("unrealized_pnl_pct", 0) or 0)  # 未實現損益率

    return {                                              # 回傳統計字典
        "trade_count": len(trades),                       # 總交易筆數
        "buy_count": len(buys),                           # 買入筆數
        "sell_count": len(sells),                         # 賣出筆數
        "closed_count": closed_count,                     # 平倉筆數
        "win_count": win_count,                           # 獲利次數
        "loss_count": loss_count,                         # 虧損次數
        "breakeven_count": len(breakeven),                # 搶平次數
        "win_rate": round(win_rate, 4),                   # 勝率
        "avg_win": round(avg_win, 2),                     # 平均獲利
        "avg_loss": round(avg_loss, 2),                   # 平均虧損
        "profit_loss_ratio": round(profit_loss_ratio, 2), # 賺賠比
        "total_realized_pnl": total_realized,             # 累計實現損益
        "largest_win": round(max(wins), 2) if wins else 0.0,    # 最大單筆獲利
        "largest_loss": round(min(losses), 2) if losses else 0.0,  # 最大單筆虧損
        "total_commission": total_commission,             # 累計手續費
        "total_tax": total_tax,                           # 累計證交稅
        "trading_span_days": span_days,                   # 交易跨度
        "trades_per_week": round(trades_per_week, 2),     # 每週交易頻率
        "initial_cash": initial_cash,                     # 初始資金
        "cash": cash,                                     # 目前現金
        "total_assets": round(total_assets, 2),           # 總資產
        "total_return": round(total_return, 2),           # 總損益
        "total_return_pct": round(total_return_pct, 4),   # 總報酬率
        "unrealized_pnl": round(unrealized_pnl, 2),       # 未實現損益
        "unrealized_pnl_pct": round(unrealized_pnl_pct, 4),  # 未實現損益率
        "holding_count": int(portfolio_summary.get("holding_count", 0) or 0),  # 持股檔數
    }


# =====================================================================
# Prompt 組裝
# =====================================================================

def _format_trade_row(trade: Dict[str, Any]) -> str:       # 格式化單筆交易
    """將一筆交易紀錄轉為可讀文字列。"""                    # 函式說明
    side = "買入" if trade.get("side") == "buy" else "賣出"  # 買賣方向
    pnl = trade.get("realized_pnl")                       # 實現損益
    pnl_text = f"，實現損益 {format_number(pnl)}" if trade.get("side") == "sell" else ""  # 賣出附損益
    return (                                              # 組裝文字
        f"- [{trade.get('date')}] {side} {trade.get('stock_id')} "
        f"{trade.get('amount')} 股 @ {format_number(trade.get('price'))}"
        f"{pnl_text}（手續費 {format_number(trade.get('commission'))}）"
    )


def build_evaluation_prompt(                              # 組裝使用者提示詞
    trade_history: List[Dict[str, Any]],
    portfolio_summary: Dict[str, Any],
    stats: Optional[Dict[str, Any]] = None,
) -> str:
    """將交易紀錄、帳戶摘要與統計指標整理為給 OpenAI 的提示詞。"""  # 函式說明
    stats = stats or compute_trade_stats(trade_history, portfolio_summary)  # 若未提供則現算
    lines = [                                             # 組裝提示詞各行
        "請根據以下虛擬交易資料，產出「AI 交易績效診斷與優化報告」（Markdown、繁體中文）。",
        "",
        "### 帳戶總覽",
        f"- 初始資金：{format_number(stats['initial_cash'])} 元",
        f"- 目前現金：{format_number(stats['cash'])} 元",
        f"- 帳戶總資產：{format_number(stats['total_assets'])} 元",
        f"- 總損益：{format_number(stats['total_return'])} 元（{stats['total_return_pct']:.2%}）",
        f"- 未實現損益：{format_number(stats['unrealized_pnl'])} 元（{stats['unrealized_pnl_pct']:.2%}）",
        f"- 目前持股檔數：{stats['holding_count']} 檔",
        "",
        "### 交易統計摘要",
        f"- 總交易筆數：{stats['trade_count']}（買入 {stats['buy_count']} / 賣出 {stats['sell_count']}）",
        f"- 已平倉筆數：{stats['closed_count']}（獲利 {stats['win_count']} / 虧損 {stats['loss_count']} / 搶平 {stats['breakeven_count']}）",
        f"- 勝率：{stats['win_rate']:.2%}",
        f"- 平均獲利：{format_number(stats['avg_win'])} 元 / 平均虧損：{format_number(stats['avg_loss'])} 元",
        f"- 賺賠比（平均獲利÷平均虧損絕對值）：{stats['profit_loss_ratio']:.2f}",
        f"- 累計實現損益：{format_number(stats['total_realized_pnl'])} 元",
        f"- 最大單筆獲利：{format_number(stats['largest_win'])} 元 / 最大單筆虧損：{format_number(stats['largest_loss'])} 元",
        f"- 累計手續費：{format_number(stats['total_commission'])} 元 / 累計證交稅：{format_number(stats['total_tax'])} 元",
        f"- 交易跨度：{stats['trading_span_days']} 天，平均每週約 {stats['trades_per_week']:.2f} 筆交易",
        "",
        "### 交易明細（依時間順序）",
    ]
    if trade_history:                                     # 若有交易紀錄
        for t in trade_history:                           # 逐筆列出
            lines.append(_format_trade_row(t))            # 加入格式化列
    else:                                                 # 無交易
        lines.append("- （尚無交易紀錄）")                   # 提示無資料

    lines.extend([                                        # 結尾要求
        "",
        "請特別檢視：是否過度頻繁交易？是否未停損導致虧損擴大？是否過早獲利了結？",
        "並針對勝率與賺賠比提出可執行的修正建議。",
    ])
    return "\n".join(lines)                               # 回傳完整提示詞


# =====================================================================
# OpenAI 呼叫與本地備援
# =====================================================================

def _call_openai_markdown(prompt: str, api_key: str, model: str) -> str:
    """呼叫 OpenAI Chat API，回傳 Markdown 診斷報告。"""      # 函式說明
    from openai import OpenAI                              # 延遲匯入
    client = OpenAI(api_key=api_key)                       # 建立用戶端
    completion = client.chat.completions.create(           # 一般文字完成（Markdown 輸出）
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},  # 系統角色
            {"role": "user", "content": prompt},           # 使用者資料
        ],
        temperature=0.4,                                   # 略低溫度以求穩定分析
    )
    content = completion.choices[0].message.content        # 取出回覆文字
    if not content or not content.strip():                 # 若為空
        raise ValueError("OpenAI 未回傳有效內容")            # 拋錯觸發備援
    return content.strip()                                 # 回傳 Markdown


def _rule_based_report(                                   # 本地規則式 Markdown 報告
    trade_history: List[Dict[str, Any]],
    portfolio_summary: Dict[str, Any],
    stats: Dict[str, Any],
) -> str:
    """在無 OpenAI 時，依統計指標產生同格式的 Markdown 診斷報告。"""  # 函式說明
    issues: List[str] = []                                # 行為問題清單
    suggestions: List[str] = []                           # 優化建議清單

    if stats["trade_count"] == 0:                         # 尚無交易
        return (
            "# AI 交易績效診斷與優化報告\n\n"
            "> [本地規則式診斷] 尚無交易紀錄，無法進行績效分析。\n\n"
            "## 一、績效摘要\n"
            f"- 初始資金 {format_number(stats['initial_cash'])} 元，目前現金 {format_number(stats['cash'])} 元。\n\n"
            "## 四、具體優化建議\n"
            "1. 建立明確的進出場規則後再開始模擬下單。\n"
            "2. 每筆交易前先設定停損與目標價，避免情緒化操作。\n"
            "3. 累積至少 10 筆平倉紀錄後再進行勝率與賺賠比覆盤。\n"
        )

    if stats["trades_per_week"] >= 5:                     # 交易過於頻繁
        issues.append(f"平均每週約 {stats['trades_per_week']:.1f} 筆交易，頻率偏高，手續費與稅負合計 "
                      f"{format_number(stats['total_commission'] + stats['total_tax'])} 元可能侵蝕獲利。")
        suggestions.append("將交易頻率控制在每週 2 筆以內，並以「訊號品質」取代「訊號數量」。")

    if stats["win_rate"] < 0.4 and stats["closed_count"] >= 3:  # 勝率偏低
        issues.append(f"勝率僅 {stats['win_rate']:.1%}（{stats['win_count']} 勝 / {stats['loss_count']} 敗），"
                      "進場條件可能過於寬鬆或缺乏趨勢確認。")
        suggestions.append("提高進場門檻：等待量價與基本面同向時再進場，避免逆勢抄底。")

    if stats["profit_loss_ratio"] < 1.0 and stats["closed_count"] >= 3:  # 賺賠比不佳
        issues.append(f"賺賠比 {stats['profit_loss_ratio']:.2f} 低於 1，平均獲利 {format_number(stats['avg_win'])} 元"
                      f" 不足以覆蓋平均虧損 {format_number(abs(stats['avg_loss']))} 元。")
        suggestions.append("讓獲利部位多跑、虧損部位快砍：設定固定停損（如 -5%）與移動停利。")

    if stats["largest_loss"] < 0 and abs(stats["largest_loss"]) > abs(stats["avg_win"]) * 1.5:  # 單筆大虧
        issues.append(f"最大單筆虧損 {format_number(stats['largest_loss'])} 元明顯大於平均獲利，"
                      "可能存在未執行停損、放任虧損擴大的情況。")
        suggestions.append("每筆進場前寫下停損價並嚴格執行，單筆最大虧損不超過帳戶淨值 2%。")

    if stats["avg_win"] > 0 and stats["largest_win"] < stats["avg_win"] * 1.2 and stats["closed_count"] >= 3:
        issues.append("獲利單差異不大，可能過早獲利了結，未能讓趨勢單充分發展。")
        suggestions.append("對趨勢明確的標的採用移動停利，避免在小幅獲利後即全數出場。")

    if stats["buy_count"] > stats["sell_count"] * 2:      # 買多賣少
        issues.append(f"買入 {stats['buy_count']} 次但僅賣出 {stats['sell_count']} 次，"
                      "部位可能過度累積，現金水位偏低。")
        suggestions.append("定期檢視持股集中度，單一標的不超過總資產 20%。")

    if not issues:                                        # 若無明顯問題
        issues.append("整體交易紀律尚可，但仍需持續追蹤勝率與賺賠比的穩定性。")
    if not suggestions:                                   # 若無建議
        suggestions.append("維持現有紀律，並以交易日誌記錄每筆進出場理由以便覆盤。")

    issues_text = "\n".join(f"- {x}" for x in issues)      # 問題條列
    sugg_text = "\n".join(f"{i}. {s}" for i, s in enumerate(suggestions, 1))  # 建議編號條列

    return (
        "# AI 交易績效診斷與優化報告\n\n"
        "> [本地規則式診斷] OpenAI 服務未啟用或呼叫失敗，以下為依統計指標自動生成的覆盤報告。\n\n"
        "## 一、績效摘要\n"
        f"- 帳戶總資產：**{format_number(stats['total_assets'])}** 元\n"
        f"- 總損益：**{format_number(stats['total_return'])}** 元（{stats['total_return_pct']:.2%}）\n"
        f"- 累計實現損益：**{format_number(stats['total_realized_pnl'])}** 元\n"
        f"- 未實現損益：**{format_number(stats['unrealized_pnl'])}** 元\n"
        f"- 累計交易成本（手續費+稅）：**{format_number(stats['total_commission'] + stats['total_tax'])}** 元\n\n"
        "## 二、勝率與賺賠比分析\n"
        f"- 勝率：**{stats['win_rate']:.1%}**（{stats['win_count']} 勝 / {stats['loss_count']} 敗 / "
        f"{stats['breakeven_count']} 搶平）\n"
        f"- 平均獲利：**{format_number(stats['avg_win'])}** 元\n"
        f"- 平均虧損：**{format_number(stats['avg_loss'])}** 元\n"
        f"- 賺賠比：**{stats['profit_loss_ratio']:.2f}**\n"
        f"- 最大單筆獲利 / 虧損：{format_number(stats['largest_win'])} / {format_number(stats['largest_loss'])} 元\n\n"
        "## 三、交易行為診斷（頻率 / 停損 / 獲利了結）\n"
        f"{issues_text}\n\n"
        "## 四、具體優化建議\n"
        f"{sugg_text}\n\n"
        "## 五、風險提醒\n"
        "- 模擬交易績效不代表實盤結果；實盤需考慮滑價、流動性與心理壓力。\n"
        "- 請持續記錄每筆交易的進出場理由，並定期以本工具覆盤調整策略。\n"
    )


# =====================================================================
# 主函式
# =====================================================================

def evaluate_trade_performance(                           # 主入口函式
    trade_history: List[Dict[str, Any]],                  # 虛擬交易紀錄
    portfolio_summary: Dict[str, Any],                    # 帳戶總覽（含 last_valuation）
    api_key: Optional[str] = None,                        # OpenAI 金鑰（None=設定檔，""=強制本地）
    model: Optional[str] = None,                          # 模型名稱
) -> str:
    """
    利用 OpenAI 對虛擬交易進行績效與勝率診斷，回傳繁體中文 Markdown 報告。
    無金鑰或 API 失敗時，自動退回本地規則式 Markdown 報告。
    """
    stats = compute_trade_stats(trade_history, portfolio_summary)  # 先算統計指標
    prompt = build_evaluation_prompt(trade_history, portfolio_summary, stats)  # 組裝提示詞
    key = api_key if api_key is not None else settings.openai_api_key  # 決定金鑰
    model = model or settings.openai_model                # 決定模型

    if key:                                               # 若有金鑰
        try:                                              # 嘗試呼叫 OpenAI
            report = _call_openai_markdown(prompt, key, model)  # 取得 AI 報告
            if not report.startswith("#"):                # 若 AI 未加標題
                report = "# AI 交易績效診斷與優化報告\n\n" + report  # 補上標題
            return report                                 # 回傳 Markdown
        except Exception:                                 # API 失敗
            pass                                          # 落入本地備援

    return _rule_based_report(trade_history, portfolio_summary, stats)  # 本地 Markdown 報告


if __name__ == "__main__":                                # 直接執行示範
    sample_trades = [                                     # 範例交易紀錄
        {"side": "buy", "stock_id": "2330", "date": "2025-01-02", "price": 500, "amount": 100,
         "commission": 71.25, "realized_pnl": 0},
        {"side": "sell", "stock_id": "2330", "date": "2025-02-01", "price": 550, "amount": 50,
         "commission": 39.19, "tax": 82.5, "realized_pnl": 2428.06},
    ]
    sample_summary = {                                    # 範例帳戶摘要
        "initial_cash": 1_000_000, "cash": 527_428.06,
        "holding_count": 1, "last_valuation": {
            "total_assets": 1_027_428.06, "total_return": 27_428.06,
            "total_return_pct": 0.0274, "unrealized_pnl": 5_000, "unrealized_pnl_pct": 0.10,
        },
    }
    print(evaluate_trade_performance(sample_trades, sample_summary, api_key=""))  # 本地示範
