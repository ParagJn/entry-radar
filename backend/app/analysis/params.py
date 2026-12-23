"""Every tunable threshold of the engine lives here (defaults follow PLAN.md)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Params:
    # --- features
    vol_window: int = 20            # vol_ratio = volume / mean(previous 20 sessions)
    min_rows: int = 30              # below this the engine returns a graceful empty result

    # --- flags
    ign_ret: float = 0.07           # IGNITION: ret >= +7% ...
    ign_vol: float = 4.0            # ... and vol_ratio >= 4
    flush_ret: float = -0.04        # FLUSH: ret <= -4% ...
    flush_vol: float = 2.0          # ... and vol_ratio >= 2
    flush_dd: float = -15.0         # or dd20 <= -15% (percent) ...
    flush_dd_vol: float = 1.8       # ... with vol_ratio >= 1.8
    flush_cooldown: int = 3         # sessions between two flush flags
    base_min_days: int = 3          # QUIET_BASE: >= 3 consecutive quiet closes
    base_vol: float = 0.7           # quiet = vol_ratio < 0.7
    base_near_low: float = 0.08     # ... within 8% of the 20-day low
    low_deliv_vol: float = 3.0      # LOW_DELIVERY_SPIKE: vol_ratio >= 3
    low_deliv_pct: float = 20.0     # ... and delivery % < 20
    bulk_cr: float = 10.0           # BULK_BUY: bulk_cr >= 10
    fade_days: int = 5              # PUMP_FADE: 5 sessions after ignition close below ignition close
    ceil_tol: float = 0.02          # CEILING_REJECT / ceiling: within ~2% of a prior swing high
    reject_drop: float = 0.05       # ... then -5% ...
    reject_days: int = 3            # ... within 3 sessions
    reject_cooldown: int = 5

    # --- swings / levels
    swing_pct: float = 0.10         # zigzag threshold for the displayed swing map
    level_swing_pct: float = 0.05   # zigzag threshold for pivots used in levels
    level_tol: float = 0.015        # pivots within 1.5% are one level
    max_levels: int = 5             # per side in the output

    # --- entries
    e1_near: float = 0.015          # E1: within 1.5% of support
    e1_dd: float = -12.0            # ... and dd20 <= -12%
    e1_stop: float = 0.03           # stop = support -3%
    e2_stop: float = 0.01           # stop = flush low -1%
    e3_break: float = 0.03          # E3: close > base high * 1.03
    e3_vol: float = 1.5             # ... on vol_ratio >= 1.5
    e3_stop: float = 0.01           # stop = base low -1%
    e3_window: int = 15             # a base stays usable this many sessions after it ends
    e4_open_max: float = 0.04       # E4: next open <= +4% of the spike close
    e4_stop: float = 0.02           # stop = pre-ignition close -2%
    e4_bulk_lookback: int = 2       # bulk buy on the ignition day or the 2 sessions before it

    # --- exits
    scale_frac: float = 1.0 / 3.0   # sell 1/3 at each of the first three resistances
    trail_pct: float = 0.07         # trailing stop off the highest close since entry
    time_stop_days: int = 10
    ceiling_exit: float = 0.98      # never hold through the ceiling zone (exit at 98% of ceiling)
    fallback_steps: tuple = (0.06, 0.12, 0.20)  # targets when fewer than 3 resistances exist

    # --- timeline / states
    ignition_state_days: int = 10
    flush_state_days: int = 5
    fading_days: int = 10
    campaign_days: int = 20
    support_band: float = 0.015     # buy zone half-width around support
    sell_band: float = 0.015        # sell zone half-width around resistance
    flush_zone_up: float = 0.03
    base_zone_up: float = 0.02

    # --- stats / risk
    thin_n: int = 8                 # n < 8 => thin sample
