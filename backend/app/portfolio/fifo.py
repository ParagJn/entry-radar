"""FIFO matching of sells against buys for one symbol, with exact fee/STT allocation.

Pure: takes plain dicts (one per transaction), returns pieces and the lots still held, or raises LedgerError with a
plain-English sentence when a sale needs more shares than were held on that day.

Transaction dict keys used: id, symbol, side ('buy'|'sell'), txn_date, quantity, price_paise, fees_paise, stt_paise,
created_at, and (buys) rule_id, stop_paise, target_paise.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .money import add_months, allocate, cumulative_share


class LedgerError(ValueError):
    """The ledger breaks the rule 'you cannot sell shares you did not hold'. str(e) is a plain sentence."""

    def __init__(self, message: str, txn_id: str | None = None):
        super().__init__(message)
        self.txn_id = txn_id


@dataclass(frozen=True)
class Piece:
    """One slice of a sale matched to one purchase."""
    sell_txn_id: str
    buy_txn_id: str
    symbol: str
    qty: int
    buy_date: date
    sell_date: date
    buy_price_paise: int
    sell_price_paise: int
    buy_fee_paise: int      # share of the buy's fees that belongs to this piece
    sell_fee_paise: int
    buy_stt_paise: int
    sell_stt_paise: int
    cost_paise: int         # qty * buy price + buy_fee_paise
    proceeds_paise: int     # qty * sell price - sell_fee_paise
    gain_paise: int         # proceeds - cost (tax basis: STT is not deducted)
    net_cash_paise: int     # gain - STT paid on both legs
    holding_class: str      # short | long | intraday

    @property
    def fees_paise(self) -> int:
        return self.buy_fee_paise + self.sell_fee_paise

    @property
    def stt_paise(self) -> int:
        return self.buy_stt_paise + self.sell_stt_paise

    @property
    def days_held(self) -> int:
        return max(0, (self.sell_date - self.buy_date).days)


@dataclass
class Lot:
    """A purchase and how much of it is still held."""
    txn: dict
    qty_total: int
    consumed: int = 0

    @property
    def qty_remaining(self) -> int:
        return self.qty_total - self.consumed

    @property
    def remaining_cost_paise(self) -> int:
        """Remaining shares at the buy price plus the buy's fees that have not yet been used by a sale."""
        t = self.txn
        fee_left = cumulative_share(t["fees_paise"], self.qty_total, self.consumed, self.qty_total)
        return self.qty_remaining * t["price_paise"] + fee_left

    @property
    def remaining_stt_paise(self) -> int:
        t = self.txn
        return cumulative_share(t["stt_paise"], self.qty_total, self.consumed, self.qty_total)

    @property
    def total_cost_paise(self) -> int:
        """Whole purchase: shares at the buy price plus all buy fees."""
        t = self.txn
        return self.qty_total * t["price_paise"] + t["fees_paise"]


@dataclass
class LedgerResult:
    pieces: list[Piece] = field(default_factory=list)
    lots: list[Lot] = field(default_factory=list)     # every buy, in FIFO order (qty_remaining may be 0)

    @property
    def open_lots(self) -> list[Lot]:
        return [l for l in self.lots if l.qty_remaining > 0]


def classify(buy_date: date, sell_date: date, holding_months: int = 12) -> str:
    """intraday (same day) | long (sold AFTER buy date + holding_months) | short. Exactly 12 months is still short."""
    if buy_date == sell_date:
        return "intraday"
    return "long" if sell_date > add_months(buy_date, holding_months) else "short"


def sort_key(t: dict):
    """Chronological; on the same day buys come before sales (so a same-day round trip is valid), then entry order."""
    return (t["txn_date"], 0 if t["side"] == "buy" else 1, t["created_at"], t["id"])


def _shares(n: int) -> str:
    return f"{n} share" if n == 1 else f"{n} shares"


def simulate(txns: list[dict], holding_months: int = 12) -> LedgerResult:
    """Replay one symbol's transactions chronologically. Raises LedgerError at the first impossible sale."""
    res = LedgerResult()
    open_lots: list[Lot] = []
    for t in sorted(txns, key=sort_key):
        if t["side"] == "buy":
            lot = Lot(txn=t, qty_total=int(t["quantity"]))
            res.lots.append(lot)
            open_lots.append(lot)
            continue
        want = int(t["quantity"])
        held = sum(l.qty_remaining for l in open_lots)
        if want > held:
            raise LedgerError(
                f"You only held {_shares(held)} of {t['symbol']} on {t['txn_date'].isoformat()}, "
                f"so you cannot sell {want}.", t["id"])
        takes: list[tuple[Lot, int]] = []
        need = want
        for lot in open_lots:
            if need == 0:
                break
            take = min(need, lot.qty_remaining)
            takes.append((lot, take))
            need -= take
        weights = [take for _, take in takes]
        sell_fees = allocate(int(t["fees_paise"]), weights)
        sell_stts = allocate(int(t["stt_paise"]), weights)
        for (lot, take), sfee, sstt in zip(takes, sell_fees, sell_stts):
            b = lot.txn
            bfee = cumulative_share(b["fees_paise"], lot.qty_total, lot.consumed, lot.consumed + take)
            bstt = cumulative_share(b["stt_paise"], lot.qty_total, lot.consumed, lot.consumed + take)
            cost = take * b["price_paise"] + bfee
            proceeds = take * t["price_paise"] - sfee
            gain = proceeds - cost
            res.pieces.append(Piece(
                sell_txn_id=t["id"], buy_txn_id=b["id"], symbol=t["symbol"], qty=take,
                buy_date=b["txn_date"], sell_date=t["txn_date"],
                buy_price_paise=b["price_paise"], sell_price_paise=t["price_paise"],
                buy_fee_paise=bfee, sell_fee_paise=sfee, buy_stt_paise=bstt, sell_stt_paise=sstt,
                cost_paise=cost, proceeds_paise=proceeds, gain_paise=gain, net_cash_paise=gain - bstt - sstt,
                holding_class=classify(b["txn_date"], t["txn_date"], holding_months),
            ))
            lot.consumed += take
        open_lots = [l for l in open_lots if l.qty_remaining > 0]
    return res
