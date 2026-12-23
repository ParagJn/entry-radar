"""Pattern flags. Every flag on day D uses data up to D only (so the replay timeline is walk-forward)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .params import Params


def _f(x, nd=1):
    return round(float(x), nd)


def compute_flags(d: pd.DataFrame, p: Params, avail: dict, pivots: list[dict]) -> dict:
    n = len(d)
    close = d["close"].to_numpy(float)
    low_f = d["low_f"].to_numpy(float)
    ret = d["ret"].to_numpy(float)
    vr = d["vol_ratio"].to_numpy(float)
    dd20 = d["dd20"].to_numpy(float)
    lo20 = d["lo20"].to_numpy(float)
    deliv = d["delivery_pct"].to_numpy(float)
    bulk = d["bulk_cr"].to_numpy(float)
    dates = d["date"].dt.strftime("%Y-%m-%d").tolist()
    has_vol = avail["has_volume"]

    def nz(a):
        return np.nan_to_num(a, nan=np.nan)

    with np.errstate(invalid="ignore"):
        ign = (ret >= p.ign_ret) & (vr >= p.ign_vol) if has_vol else np.zeros(n, bool)
        flush_raw = (
            ((ret <= p.flush_ret) & (vr >= p.flush_vol)) | ((dd20 <= p.flush_dd) & (vr >= p.flush_dd_vol))
            if has_vol else np.zeros(n, bool)
        )
        lowdel = ((vr >= p.low_deliv_vol) & (deliv < p.low_deliv_pct)) if (has_vol and avail["has_delivery"]) else np.zeros(n, bool)
        bulkb = (bulk >= p.bulk_cr) if avail["has_deals"] else np.zeros(n, bool)
        quiet = ((vr < p.base_vol) & (close <= lo20 * (1 + p.base_near_low))) if has_vol else np.zeros(n, bool)
    ign = np.asarray(ign, bool)
    lowdel = np.asarray(lowdel, bool)
    bulkb = np.asarray(bulkb, bool)
    quiet = np.asarray(quiet, bool)

    # flush with cooldown
    flush = np.zeros(n, bool)
    last = -10**9
    for i in range(n):
        if flush_raw[i] and i - last > p.flush_cooldown:
            flush[i] = True
            last = i

    # pump fade: p.fade_days sessions after an ignition the close is below the ignition close
    fade = np.zeros(n, bool)
    fade_ref = {}
    for k in np.flatnonzero(ign):
        j = k + p.fade_days
        if j < n and close[j] < close[k]:
            fade[j] = True
            fade_ref[j] = int(k)

    # quiet bases (running hi/lo, causal)
    base_at: list[dict | None] = [None] * n
    base_flag = np.zeros(n, bool)
    run_start, run_hi, run_lo, run_len = -1, 0.0, 0.0, 0
    latest = None
    bid = 0
    run_id = -1
    for i in range(n):
        if quiet[i]:
            if run_len == 0:
                run_start, run_hi, run_lo = i, close[i], close[i]
            else:
                run_hi, run_lo = max(run_hi, close[i]), min(run_lo, close[i])
            run_len += 1
            if run_len == p.base_min_days:
                base_flag[i] = True
                bid += 1
                run_id = bid
            if run_len >= p.base_min_days:
                latest = {"id": run_id, "start": run_start, "end": i, "hi": float(run_hi), "lo": float(run_lo), "active": True}
        else:
            run_len = 0
            if latest is not None and latest["active"]:
                latest = dict(latest, active=False)
        base_at[i] = latest

    # ceiling reject: near a confirmed swing high, then -5% within 3 sessions
    hi_piv = [pv for pv in pivots if pv["kind"] == "high"]
    near_ref = np.full(n, np.nan)
    pi = 0
    known: list[float] = []
    hi_piv_sorted = sorted(hi_piv, key=lambda x: x["conf"])
    for j in range(n):
        while pi < len(hi_piv_sorted) and hi_piv_sorted[pi]["conf"] <= j:
            known.append(hi_piv_sorted[pi]["px"])
            pi += 1
        if known:
            best = min(known, key=lambda h: abs(close[j] / h - 1.0))
            if abs(close[j] / best - 1.0) <= p.ceil_tol:
                near_ref[j] = best
    reject = np.zeros(n, bool)
    reject_ref: dict[int, float] = {}
    last = -10**9
    for i in range(1, n):
        if i - last <= p.reject_cooldown:
            continue
        for j in range(max(0, i - p.reject_days), i):
            if not np.isnan(near_ref[j]) and close[i] <= close[j] * (1 - p.reject_drop):
                reject[i] = True
                reject_ref[i] = float(near_ref[j])
                last = i
                break

    flags: list[dict] = []

    def add(i, typ, sev, title, detail):
        flags.append({
            "date": dates[i], "type": typ, "severity": int(min(3, max(1, sev))),
            "title": title, "detail": detail, "price": round(float(close[i]), 2),
        })

    for i in range(n):
        if ign[i]:
            sev = 1 + int(ret[i] >= 0.10) + int(vr[i] >= 8)
            add(i, "IGNITION", sev, f"Ignition day: {ret[i]*100:+.1f}% on {vr[i]:.1f}x volume",
                "A sharp up-move on volume several times the recent norm. This is the typical start of a pump-style leg, "
                "but it can also be genuine news. Do not chase the spike itself.")
        if flush[i]:
            sev = 1 + int(ret[i] <= -0.08) + int(vr[i] >= 4)
            add(i, "FLUSH", sev, f"Flush: {ret[i]*100:+.1f}% on {vr[i]:.1f}x volume, {dd20[i]:.0f}% off the 20-day high",
                "A heavy-volume drop that can shake out weak holders. Patterns like this are sometimes followed by a rebound "
                "when the flush low holds.")
        if base_flag[i]:
            b = base_at[i]
            add(i, "QUIET_BASE", 1, f"Quiet base: {p.base_min_days}+ low-volume closes near the 20-day low",
                f"Volume has dried up (under {p.base_vol:.1f}x normal) while price sits within {p.base_near_low*100:.0f}% of its "
                f"20-day low. Bases like this often precede a spark. Current base range {b['lo']:.2f} to {b['hi']:.2f}.")
        if lowdel[i]:
            sev = 2 + int(deliv[i] < 12)
            add(i, "LOW_DELIVERY_SPIKE", sev, f"Low-delivery spike: {vr[i]:.1f}x volume, only {deliv[i]:.0f}% delivered",
                "Heavy trading but few shares were actually taken into delivery, which means most of the volume was intraday "
                "churn. Such days are a known marker of volume that is not backed by real holding.")
        if bulkb[i]:
            sev = 2 + int(bulk[i] >= 25)
            add(i, "BULK_BUY", sev, f"Bulk/block buying: {bulk[i]:.1f} Cr bought",
                "Large disclosed bulk or block purchases on this day. Repeated buying by the same parties can mark an "
                "accumulation campaign.")
        if fade[i]:
            k = fade_ref[i]
            gap = (close[i] / close[k] - 1) * 100
            add(i, "PUMP_FADE", 2 + int(gap <= -5), f"Pump fade: {p.fade_days} sessions after the {dates[k]} ignition, price is {gap:.1f}% below it",
                "The spike did not hold. A move that fully retraces within days is a classic sign of a short-lived pump pattern.")
        if reject[i]:
            ref = reject_ref[i]
            add(i, "CEILING_REJECT", 2, f"Ceiling rejection near {ref:.1f}: dropped 5%+ within {p.reject_days} sessions",
                "Price came within 2% of an earlier swing high and was sold hard right away. Repeated rejections at the "
                "same area mark a ceiling.")

    flags.sort(key=lambda f: f["date"])
    return {
        "flags": flags, "ign": ign, "flush": flush, "lowdel": lowdel, "bulk": bulkb, "fade": fade,
        "reject": reject, "quiet": quiet, "base_at": base_at, "base_flag": base_flag,
    }
