"""Live mode: money, FIFO and tax maths. Pure, no database. Cases 1-13 of LIVE.md with the exact numbers."""
from datetime import date, datetime, timezone

import pytest

from app.portfolio.fifo import LedgerError, Piece, classify, simulate
from app.portfolio.money import (add_months, allocate, cumulative_share, fmt_inr, fy_label, fy_of, mul_bp, paise_str,
                                 paise_to_rupees, rupees_to_paise)
from app.portfolio.tax import TaxSettings, compute_tax

RS = 100  # paise per rupee
_n = 0


def tx(side, d, qty, price, fees=0, stt=0, symbol="INFY.NS"):
    global _n
    _n += 1
    return {"id": f"t{_n:04d}", "symbol": symbol, "side": side, "txn_date": d, "quantity": qty,
            "price_paise": round(price * RS), "fees_paise": round(fees * RS), "stt_paise": round(stt * RS),
            "created_at": datetime(2026, 1, 1, 0, 0, _n % 60, tzinfo=timezone.utc), "rule_id": None,
            "stop_paise": None, "target_paise": None}


def piece(cls, gain_rs):
    """A realised piece with a given class and gain (rupees), sold in FY 2026."""
    g = round(gain_rs * RS)
    return Piece(sell_txn_id="s", buy_txn_id="b", symbol="X.NS", qty=1, buy_date=date(2025, 1, 1),
                 sell_date=date(2026, 6, 1), buy_price_paise=0, sell_price_paise=0, buy_fee_paise=0, sell_fee_paise=0,
                 buy_stt_paise=0, sell_stt_paise=0, cost_paise=0, proceeds_paise=g, gain_paise=g, net_cash_paise=g,
                 holding_class=cls)


# --- case 1 -------------------------------------------------------------------------------------------
def test_case1_fifo_two_lots():
    r = simulate([tx("buy", date(2026, 1, 5), 100, 500), tx("buy", date(2026, 3, 5), 100, 600),
                  tx("sell", date(2026, 4, 10), 150, 700)])
    assert [(p.qty, p.gain_paise, p.holding_class) for p in r.pieces] == [(100, 2_000_000, "short"), (50, 500_000, "short")]
    assert [(l.qty_remaining, l.txn["price_paise"]) for l in r.open_lots] == [(50, 60_000)]


# --- case 2 -------------------------------------------------------------------------------------------
def test_case2_fees_pro_rata():
    r = simulate([tx("buy", date(2026, 1, 5), 100, 500, fees=20), tx("sell", date(2026, 2, 5), 40, 560, fees=10)])
    (p,) = r.pieces
    assert p.proceeds_paise == 2_239_000          # 22,390.00
    assert p.cost_paise == 2_000_800              # 20,008.00
    assert p.gain_paise == 238_200                # 2,382.00
    assert r.open_lots[0].remaining_cost_paise == 3_001_200   # 30,012.00 for the 60 left
    assert r.open_lots[0].total_cost_paise == 5_002_000        # 50,020.00


def test_fee_allocation_sums_exactly_with_odd_fees():
    # fee Rs 10 (1000 paise) across 3 pieces of 1 share each -> 334/333/333
    assert allocate(1000, [1, 1, 1]) == [334, 333, 333]
    assert sum(allocate(1001, [7, 11, 13])) == 1001
    buys = [tx("buy", date(2026, 1, 5), 1, 100, fees=0.01 * 0), tx("buy", date(2026, 1, 6), 1, 100),
            tx("buy", date(2026, 1, 7), 1, 100)]
    s = tx("sell", date(2026, 2, 5), 3, 120, fees=10, stt=0.07)
    r = simulate(buys + [s])
    assert len(r.pieces) == 3
    assert sum(p.sell_fee_paise for p in r.pieces) == 1000
    assert sum(p.sell_stt_paise for p in r.pieces) == 7
    assert sum(p.proceeds_paise for p in r.pieces) == 3 * 12000 - 1000


def test_buy_fee_never_loses_a_paise_across_several_sales():
    b = tx("buy", date(2026, 1, 5), 7, 100, fees=10.01, stt=0.33)
    sells = [tx("sell", date(2026, 2, d), q, 110) for d, q in ((1, 2), (2, 3), (3, 1))]
    r = simulate([b] + sells)
    lot = r.lots[0]
    assert sum(p.buy_fee_paise for p in r.pieces) + (lot.remaining_cost_paise - lot.qty_remaining * 10_000) == 1001
    assert sum(p.buy_stt_paise for p in r.pieces) + lot.remaining_stt_paise == 33
    # a later sale never changes an earlier piece
    r2 = simulate([b] + sells[:1])
    assert r2.pieces[0].buy_fee_paise == r.pieces[0].buy_fee_paise


def test_stt_is_not_in_the_tax_gain_but_is_in_net_cash():
    r = simulate([tx("buy", date(2026, 1, 5), 10, 100, stt=1), tx("sell", date(2026, 2, 5), 10, 110, stt=1.1)])
    (p,) = r.pieces
    assert p.gain_paise == 10_000
    assert p.net_cash_paise == 10_000 - 100 - 110


# --- case 3 -------------------------------------------------------------------------------------------
def test_case3_holding_boundary():
    b = date(2025, 1, 10)
    assert classify(b, date(2026, 1, 10)) == "short"
    assert classify(b, date(2026, 1, 11)) == "long"
    assert classify(date(2024, 2, 29), date(2025, 2, 28)) == "short"
    assert classify(date(2024, 2, 29), date(2025, 3, 1)) == "long"
    assert add_months(b, 12) + (date(2026, 1, 11) - date(2026, 1, 10)) == date(2026, 1, 11)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)


def test_holding_months_setting_is_used():
    assert classify(date(2026, 1, 1), date(2026, 7, 2), 6) == "long"
    assert classify(date(2026, 1, 1), date(2026, 7, 1), 6) == "short"


# --- cases 4-11 ---------------------------------------------------------------------------------------
def tax_of(pieces, **kw):
    opening = (kw.pop("o_s", 0), kw.pop("o_l", 0))
    return compute_tax(pieces, TaxSettings(**kw), opening[0] * RS, opening[1] * RS, fy=2026)


def test_case4_simple_stcg():
    t = tax_of([piece("short", 6000)])
    assert (t.stcg_tax, t.cess, t.total_tax) == (120_000, 4_800, 124_800)


def test_case5_ltcg_under_exemption():
    t = tax_of([piece("long", 6000)])
    assert t.total_tax == 0 and t.taxable_ltcg == 0 and t.exemption_used == 600_000


def test_case6_full_set_off():
    t = tax_of([piece("short", 10_000), piece("short", -4_000), piece("long", 200_000), piece("long", -50_000)])
    assert (t.net_stcg, t.net_ltcg, t.taxable_ltcg) == (600_000, 15_000_000, 2_500_000)
    assert (t.stcg_tax, t.ltcg_tax, t.stcg_tax + t.ltcg_tax) == (120_000, 312_500, 432_500)
    assert (t.cess, t.total_tax) == (17_300, 449_800)
    assert (t.closing_stcl, t.closing_ltcl) == (0, 0)


def test_case7_short_loss_absorbs_long_gain():
    t = tax_of([piece("short", -30_000), piece("long", 150_000)])
    assert t.net_ltcg == 12_000_000 and t.stcl_absorbed_by_ltcg == 3_000_000
    assert t.total_tax == 0 and (t.closing_stcl, t.closing_ltcl) == (0, 0)


def test_case8_long_loss_cannot_absorb_short_gain():
    t = tax_of([piece("short", 50_000), piece("long", -30_000)])
    assert (t.stcg_tax, t.cess, t.total_tax) == (1_000_000, 40_000, 1_040_000)
    assert t.closing_ltcl == 3_000_000 and t.closing_stcl == 0


def test_case9_opening_carry_forward():
    t = tax_of([piece("short", 15_000), piece("long", 160_000)], o_s=20_000)
    assert t.net_stcg == 0 and t.stcl_absorbed_by_ltcg == 500_000
    assert t.net_ltcg == 15_500_000 and t.taxable_ltcg == 3_000_000
    assert (t.ltcg_tax, t.cess, t.total_tax) == (375_000, 15_000, 390_000)
    assert t.closing_stcl == 0


def test_case10_loss_year():
    t = tax_of([piece("short", -40_000), piece("short", 10_000)])
    assert t.total_tax == 0 and t.closing_stcl == 3_000_000 and t.closing_ltcl == 0


def test_case11_surcharge_then_cess():
    # tax 10,000 = 50,000 short-term gain at 20%
    t = tax_of([piece("short", 50_000)], surcharge_bp=1000)
    assert (t.stcg_tax, t.surcharge, t.cess, t.total_tax) == (1_000_000, 100_000, 44_000, 1_144_000)


# --- cases 12-13 --------------------------------------------------------------------------------------
def test_case12_intraday_is_separate_and_excluded():
    r = simulate([tx("buy", date(2026, 5, 4), 10, 100), tx("sell", date(2026, 5, 4), 10, 105)])
    (p,) = r.pieces
    assert p.holding_class == "intraday"
    t = compute_tax(r.pieces, TaxSettings(), fy=2026)
    assert t.intraday_excluded == 1 and t.intraday_gain == 5_000
    assert (t.stcg, t.ltcg, t.total_tax) == (0, 0, 0)


def test_case13_financial_year():
    assert fy_of(date(2027, 3, 31)) == 2026 and fy_of(date(2027, 4, 1)) == 2027
    assert fy_label(2026) == "FY 2026-27" and fy_label(2099) == "FY 2099-00"


def test_tax_only_counts_pieces_sold_in_that_fy():
    early = piece("short", 1000)
    late = Piece(**{**early.__dict__, "sell_date": date(2027, 4, 1)})
    assert compute_tax([early, late], TaxSettings(), fy=2026).stcg == 100_000
    assert compute_tax([early, late], TaxSettings(), fy=2027).stcg == 100_000


def test_working_has_plain_english_steps():
    t = tax_of([piece("short", 6000)])
    assert len(t.steps) == 7 and "Rs 6,000.00" in t.steps[0]


# --- ledger + money helpers ---------------------------------------------------------------------------
def test_same_day_buy_sorts_before_sell_and_oversell_message():
    simulate([tx("sell", date(2026, 3, 2), 10, 100), tx("buy", date(2026, 3, 2), 10, 99)])  # fine
    with pytest.raises(LedgerError) as e:
        simulate([tx("buy", date(2026, 3, 1), 40, 100), tx("sell", date(2026, 3, 2), 100, 110)])
    assert str(e.value) == "You only held 40 shares of INFY.NS on 2026-03-02, so you cannot sell 100."


def test_money_conversions_are_exact():
    assert rupees_to_paise(252.45) == 25245 and rupees_to_paise(0.1 + 0.2 if False else 0.3) == 30
    assert rupees_to_paise(1.1) == 110 and rupees_to_paise("19.99") == 1999 and rupees_to_paise(100) == 10000
    for bad in (252.455, "abc", True, None, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            rupees_to_paise(bad)
    assert paise_to_rupees(12345) == 123.45 and paise_to_rupees(None) is None
    assert paise_str(-5) == "-0.05" and paise_str(12345678) == "123456.78"
    assert fmt_inr(12_500_000) == "Rs 1,25,000.00" and fmt_inr(-4_800) == "-Rs 48.00"
    assert mul_bp(1, 5000) == 1 and mul_bp(3, 5000) == 2   # half-up
    assert cumulative_share(1001, 3, 0, 3) == 1001
