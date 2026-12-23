"""Coach: beginner-friendly learning notes written next to the numbers the app already computed.

Teach, never advise. Every number in a note comes from a digest of computed values (numbers, dates and enum
codes only). Deterministic templates are the fallback for every note, so the endpoint never fails.
"""

KIND_ANALYSIS = "analysis"
KIND_LAB = "lab"

GROUP_A = ["verdict", "chart_story", "chart_reading", "swing_map", "risk", "delivery_deals"]
GROUP_B = ["position_size", "entries", "entry_E1", "entry_E2", "entry_E3", "entry_E4", "exits", "trade_log"]
ANALYSIS_IDS = GROUP_A + GROUP_B
LAB_IDS = ["lab_numbers", "lab_equity", "lab_costs", "lab_trades", "lab_real"]
GROUPS = {KIND_ANALYSIS: [GROUP_A, GROUP_B], KIND_LAB: [LAB_IDS]}
SECTION_IDS = {KIND_ANALYSIS: ANALYSIS_IDS, KIND_LAB: LAB_IDS}
STORY_IDS = {"chart_story", "lab_equity"}

# Glossary term names that exist in frontend/src/glossary.ts (notes may only link to these).
GLOSSARY_TERMS = [
    "Close", "Volume", "Volume vs average", "From 20-day high", "Support", "Resistance", "Ceiling",
    "Stop-loss (stop)", "Target", "Trailing stop", "Time stop", "Position size (1/3)", "Ignition", "Flush",
    "Quiet base", "Pump fade", "Ceiling rejection", "Delivery %", "Low-delivery spike", "Bulk / block deal",
    "WAIT", "STARTER", "BUY TRIGGERED", "SELL ZONE", "Buy zone / Sell zone", "Pattern risk (0 to 100)",
    "Back-test", "Trades", "Win rate", "Median", "Worst", "Thin sample", "Why it ended", "Paper trade", "Entry",
    "Exit", "Return", "Equity curve", "Buy and hold", "Drawdown / max drop", "Expectancy", "Profit factor",
    "Slippage", "Brokerage and costs", "Overfitting (curve fitting)", "Earlier vs later (out-of-sample)",
    "Random-luck check", "Sensitivity", "Time in the market", "Position size", "Survivorship bias",
    "Average return", "Best trade",
]
