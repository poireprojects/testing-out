"""How the sector portfolio's orders are filled.

Two ways, and the app always says which one was used:

* `QuoteFills` (the default): no order is sent anywhere. A buy fills at the ASK and a sale at the BID of a quote
  fetched at that moment, so the spread is paid in full. Shown in the app as "simulated at quote".
* `AlpacaPaperFills`: real orders on a SEPARATE Alpaca paper account (its own key pair, saved for the sector agents).
  The scanner trades on the main paper account, so the two never share positions, cash or orders. Shown as
  "Alpaca paper fills". Every order carries a deterministic client_order_id, so a restart can find an order it
  already sent instead of sending it twice.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from ..broker.base import BrokerError, DuplicateOrder, OrderRejected
from ..models import OrderRequest, Quote


@dataclass
class FillResult:
    status: str                     # filled | pending | rejected | canceled
    qty: float = 0.0
    price: float = 0.0
    time: Optional[datetime] = None
    note: str = ""
    order_id: str = ""


class QuoteFills:
    kind = "simulated"
    label = "simulated at quote"
    real = False
    account = "simulated"

    def __init__(self, now: Callable[[], datetime]):
        self.now = now

    def buy(self, client_id: str, symbol: str, qty: float, limit_price: float, quote: Quote) -> FillResult:
        if quote.ask <= 0:
            return FillResult("rejected", note="no ask price")
        if quote.ask > limit_price + 1e-9:
            return FillResult("rejected", note=f"ask ${quote.ask:.2f} is above the limit ${limit_price:.2f}")
        return FillResult("filled", qty, quote.ask, self.now(), "filled at the ask of a fresh quote")

    def sell(self, client_id: str, symbol: str, qty: float, quote: Quote) -> FillResult:
        if quote.bid <= 0:
            return FillResult("rejected", note="no bid price")
        return FillResult("filled", qty, quote.bid, self.now(), "filled at the bid of a fresh quote")

    def poll(self, client_id: str) -> FillResult:
        return FillResult("rejected", note="simulated fills are immediate")

    def cancel(self, client_id: str) -> None:
        return None


class AlpacaPaperFills:
    kind = "alpaca_paper"
    label = "Alpaca paper fills"
    real = True

    def __init__(self, broker, now: Callable[[], datetime], account: str = ""):
        self.broker = broker      # an AlpacaBroker created with paper=True and the sector agents' own keys
        self.now = now
        self.account = account    # the paper account number; a position is only ever traded on its own account

    def _result(self, o) -> FillResult:
        if o is None:
            return FillResult("pending", note="order not found yet")
        if o.status == "filled":
            return FillResult("filled", float(o.filled_qty), float(o.filled_avg_price or 0), o.filled_at or self.now(),
                              "Alpaca paper fill", o.id)
        if o.status in ("canceled", "expired", "rejected", "done_for_day", "stopped", "suspended"):
            st = "rejected" if o.status == "rejected" else "canceled"
            if float(o.filled_qty or 0) > 0:   # partly filled, rest canceled: keep what filled
                return FillResult("filled", float(o.filled_qty), float(o.filled_avg_price or 0),
                                  o.filled_at or self.now(), f"partly filled, rest {o.status}", o.id)
            return FillResult(st, note=o.reject_reason or o.status, order_id=o.id)
        return FillResult("pending", float(o.filled_qty or 0), float(o.filled_avg_price or 0), None, o.status, o.id)

    def _submit(self, req: OrderRequest) -> FillResult:
        try:
            o = self.broker.submit_order(req)
        except DuplicateOrder:
            o = self.broker.get_order_by_client_id(req.client_order_id)
        except OrderRejected as exc:
            return FillResult("rejected", note=str(exc)[:200])
        return self._result(o)

    def buy(self, client_id: str, symbol: str, qty: float, limit_price: float, quote: Quote) -> FillResult:
        # a marketable DAY limit: fills now at the ask or better, never above the agent's highest price
        return self._submit(OrderRequest(symbol, "buy", "limit", client_id, qty=round(qty, 6),
                                         limit_price=round(limit_price, 2)))

    def sell(self, client_id: str, symbol: str, qty: float, quote: Optional[Quote]) -> FillResult:
        return self._submit(OrderRequest(symbol, "sell", "market", client_id, qty=round(qty, 9)))

    def poll(self, client_id: str) -> FillResult:
        try:
            return self._result(self.broker.get_order_by_client_id(client_id))
        except BrokerError as exc:
            return FillResult("pending", note=str(exc)[:200])

    def cancel(self, client_id: str) -> None:
        o = self.broker.get_order_by_client_id(client_id)
        if o is not None and o.is_open:
            self.broker.cancel_order(o.id)
