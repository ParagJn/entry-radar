"""Pattern-risk score 0-100 with named components. Components that cannot be computed are shown as
unavailable and excluded from the denominator, so the score is rescaled to the data that exists."""
from __future__ import annotations

import numpy as np

from .params import Params


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def label_for(score: float) -> str:
    if score < 25:
        return "Low"
    if score < 50:
        return "Elevated"
    if score < 75:
        return "High"
    return "Extreme"


def compute_risk(d, fl: dict | None, avail: dict, p: Params) -> dict:
    if fl is None or len(d) < 5:
        return {"score": 0, "label": "Low", "components": []}
    n = len(d)
    comps: list[dict] = []
    got = 0.0
    cap = 0.0

    def add(name, value, pts, mx, usable=True):
        nonlocal got, cap
        comps.append({"name": name, "value": value, "points": round(float(pts), 1), "max": mx})
        if usable:
            got += pts
            cap += mx

    vol = d["volume"].to_numpy(float)
    if avail["has_volume"]:
        v = vol[~np.isnan(vol)]
        k = max(1, int(np.ceil(len(v) * 0.05)))
        share = float(np.sort(v)[::-1][:k].sum() / v.sum()) if v.sum() > 0 else 0.0
        add("Volume concentration", f"top 5% of days = {share*100:.0f}% of volume",
            _clip((share - 0.20) / 0.40 * 25, 0, 25), 25)
        n_ign = int(fl["ign"].sum())
        rate = n_ign / n * 100
        add("Ignition frequency", f"{n_ign} ignition day(s) in {n} sessions",
            _clip(rate / 4.0 * 20, 0, 20), 20)
        ign_idx = np.flatnonzero(fl["ign"])
        settled = [k2 for k2 in ign_idx if k2 + p.fade_days < n]
        faded = sum(1 for k2 in settled if fl["fade"][k2 + p.fade_days])
        if settled:
            add("Pump-fade rate", f"{faded} of {len(settled)} ignitions gave back all gains within {p.fade_days} sessions",
                20 * faded / len(settled), 20)
        else:
            add("Pump-fade rate", "no settled ignition days", 0, 20)
    else:
        add("Volume concentration", "volume not available", 0, 25, usable=False)
        add("Ignition frequency", "volume not available", 0, 20, usable=False)
        add("Pump-fade rate", "volume not available", 0, 20, usable=False)

    if avail["has_delivery"] and avail["has_volume"]:
        vr = d["vol_ratio"].to_numpy(float)
        dl = d["delivery_pct"].to_numpy(float)
        with np.errstate(invalid="ignore"):
            heavy = (vr >= p.low_deliv_vol) & ~np.isnan(dl)
        nh = int(heavy.sum())
        nl = int(fl["lowdel"].sum())
        if nh:
            add("Low-delivery spike share", f"{nl} of {nh} high-volume days had delivery under {p.low_deliv_pct:.0f}%",
                15 * nl / nh, 15)
        else:
            add("Low-delivery spike share", "no high-volume days with delivery data", 0, 15)
    else:
        add("Low-delivery spike share", "delivery % not available for this source", 0, 15, usable=False)

    ret = d["ret"].to_numpy(float)[-20:]
    ret = ret[~np.isnan(ret)]
    if len(ret) >= 5:
        ann = float(np.std(ret, ddof=1) * np.sqrt(252))
        add("20-day volatility", f"{ann*100:.0f}% annualised", _clip((ann - 0.30) / 0.70 * 20, 0, 20), 20)
    else:
        add("20-day volatility", "not enough data", 0, 20, usable=False)

    score = round(got / cap * 100) if cap > 0 else 0
    return {"score": int(score), "label": label_for(score), "components": comps}
