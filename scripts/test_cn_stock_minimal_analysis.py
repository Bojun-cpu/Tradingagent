#!/usr/bin/env python3
"""Minimal backend smoke test for CN A-share analysis with AKShare + DeepSeek."""

import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def step(title: str) -> None:
    print(f"\n=== {title} ===", flush=True)


def test_akshare_quote() -> None:
    step("1. AKShare quote/history")
    import akshare as ak

    last_error = None
    df = None
    for attempt in range(1, 4):
        try:
            df = ak.stock_zh_a_hist(symbol="600519", period="daily", adjust="qfq")
            if df is not None and not df.empty:
                break
        except Exception as exc:
            last_error = exc
            print(f"AKShare attempt {attempt} failed: {exc}")
            time.sleep(2 * attempt)
    if df is None or df.empty:
        print(f"Direct AKShare failed; trying unified/cache path. last_error={last_error}")
        from tradingagents.dataflows.interface import get_china_stock_data_unified

        report = get_china_stock_data_unified("600519", "2026-05-01", datetime.now().strftime("%Y-%m-%d"))
        if not report or "错误" in report or "失败" in report:
            raise RuntimeError(f"AKShare/unified data failed for 600519; last_error={last_error}; report={report[:500] if report else report}")
        print(f"Unified/cache data length: {len(report)}")
        print(report[:1000])
        return
    print(f"AKShare rows: {len(df)}")
    print(df.tail(3).to_string(index=False))


def test_deepseek_call() -> None:
    step("2. DeepSeek chat call")
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not configured")

    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(
        model="deepseek-chat",
        api_key=api_key,
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        temperature=0.1,
        timeout=60,
    )
    response = llm.invoke("请用一句中文确认你可以用于A股市场分析。")
    content = getattr(response, "content", str(response))
    print(content[:300])


def test_market_analyst() -> None:
    step("3. Market analyst graph")
    from app.services.simple_analysis_service import create_analysis_config
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    config = create_analysis_config(
        research_depth=1,
        selected_analysts=["market"],
        quick_model="deepseek-chat",
        deep_model="deepseek-chat",
        llm_provider="deepseek",
        market_type="CN",
        data_source="akshare",
        include_sentiment=False,
        include_risk=False,
    )
    graph = TradingAgentsGraph(
        selected_analysts=["market"],
        debug=False,
        config=config,
    )
    analysis_date = datetime.now().strftime("%Y-%m-%d")
    state, decision = graph.propagate("600519", analysis_date, task_id="minimal-smoke-test")
    market_report = ""
    if isinstance(state, dict):
        market_report = state.get("market_report", "")
    else:
        market_report = getattr(state, "market_report", "")
    if not market_report:
        raise RuntimeError(f"Market analyst did not produce market_report. decision={decision}")
    print(f"market_report length: {len(market_report)}")
    print(market_report[:1000])


def main() -> int:
    os.environ.setdefault("DEFAULT_CHINA_DATA_SOURCE", "akshare")
    os.environ.setdefault("CHINA_STOCK_DATA_SOURCE", "akshare")
    os.environ.setdefault("TUSHARE_ENABLED", "false")
    os.environ.setdefault("AKSHARE_ENABLED", "true")

    try:
        test_akshare_quote()
        test_deepseek_call()
        test_market_analyst()
        print("\nMinimal CN stock analysis smoke test passed.")
        return 0
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
