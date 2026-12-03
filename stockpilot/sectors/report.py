"""What the Overview page shows for the sector agents: one plain dict, rebuilt from the database every few seconds."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Optional

from ..clock import ET, MarketCalendar
from ..config import AppSettings
from ..storage.db import Database, from_iso
from .coverage import DESK_BY_ID, DESKS
from .desk import _at, desk_stats, ensure_schema


def _hm(iso_or_dt, local: bool = False) -> str:
    t = from_iso(iso_or_dt) if isinstance(iso_or_dt, str) else iso_or_dt
    if t is None:
        return ""
    t = t.astimezone() if local else t.astimezone(ET)
    return t.strftime("%-I:%M %p").lower() if hasattr(t, "strftime") else ""


def _both(t: Optional[datetime]) -> str:
    """'8:30 am New York · 6:30 am here' (the second part only when the computer isn't on New York time)."""
    if t is None:
        return ""
    ny, here = t.astimezone(ET), t.astimezone()
    s = f"{_fmt(ny)} New York"
    if here.utcoffset() != ny.utcoffset():
        s += f" · {_fmt(here)} your time"
    return s


def _fmt(t: datetime) -> str:
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d} {'am' if t.hour < 12 else 'pm'}"


def _money(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(float(x), 4)


def sector_view(db: Optional[Database], settings: AppSettings, now: datetime, *, mode: str,
                calendar: Optional[MarketCalendar] = None, busy: Optional[list] = None) -> dict:
    sec = settings.sectors
    cal = calendar or MarketCalendar()
    view: dict = {"available": mode == "paper", "enabled": bool(sec.enabled), "mode": mode,
                  "desks": [], "lead": {}, "result": {}, "history": [], "agents": [], "timeline": [],
                  "headline": "", "detail": ""}
    if mode != "paper":
        view["headline"] = "sector agents run in paper mode only"
        view["detail"] = "they trade a separate paper portfolio and are never used with real money"
        return view
    today = now.astimezone(ET).date()
    sess = cal.session(today)
    row = None
    if db is not None:
        ensure_schema(db)
        row = db.query_one("SELECT * FROM sector_days WHERE day=?", (today.isoformat(),)) if sess else None
        if row is None:
            row = db.query_one("SELECT * FROM sector_days ORDER BY day DESC LIMIT 1")
    upcoming = sess if (sess and now < sess.close and (row is None or row["day"] != today.isoformat())) else None
    if upcoming is None and (row is None or row["status"] == "closed"):
        nxt = cal.next_session(now)
        upcoming = nxt if (row is None or nxt.day.isoformat() != row["day"]) else None
    if upcoming is not None:
        view["next"] = {"day": upcoming.day.isoformat(), "dayLabel": f"{upcoming.day:%A %b} {upcoming.day.day}",
                        "research": _both(_at(upcoming.day, sec.research_time_et)),
                        "deadline": _both(_at(upcoming.day, sec.brief_deadline_et)), "open": _both(upcoming.open),
                        "earlyClose": upcoming.early_close, "close": _both(upcoming.close)}
    busy = set(busy or [])
    day = row["day"] if row else None
    view["day"] = day or ""
    view["dayLabel"] = (lambda d: f"{d:%A %b} {d.day}")(date.fromisoformat(day)) if day else ""
    view["isToday"] = bool(day and day == today.isoformat())
    briefs = {b["desk"]: b for b in db.query("SELECT * FROM sector_briefs WHERE day=?", (day,))} if day else {}
    reqs = {r["role"]: r for r in db.query("SELECT * FROM sector_requests WHERE day=?", (day,))} if day else {}
    pos = {p["symbol"]: p for p in db.query("SELECT * FROM sector_positions WHERE day=?", (day,))} if day else {}
    pre = {}
    for b in briefs.values():
        for r in json.loads(b["premarket_cutoff"] or b["premarket_start"] or "[]"):
            pre[r["symbol"]] = r

    # ---- timeline
    if row:
        steps = [("research", row["research_at"], row["research_started_at"] is not None),
                 ("briefs due", row["deadline_at"], row["briefs_closed_at"] is not None),
                 ("lead decides", row["open_at"], row["lead_status"] not in (None, "sent")),
                 ("close-out", row["flatten_at"], row["exit_quotes_at"] is not None or row["status"] == "closed"),
                 ("result", row["close_at"], row["status"] == "closed")]
        view["timeline"] = [{"label": k, "time": _fmt(from_iso(t).astimezone(ET)) if t else "",
                             "local": _fmt(from_iso(t).astimezone()) if t else "", "done": bool(done)}
                            for k, t, done in steps]
        view["earlyClose"] = bool(row["early_close"])
        view["researchNote"] = row["research_note"] or ""

    # ---- the three desks
    for d in DESKS:
        b = briefs.get(d.id)
        rq = reqs.get(d.id)
        st = desk_stats(db, d.id) if db is not None else {}
        card = {"id": d.id, "name": d.name, "agent": f"StarNet agent api-{d.session_id}",
                "agentName": getattr(sec, f"{d.id}_agent", "") or "",
                "companies": [{"symbol": c.symbol, "name": c.name,
                               "move": (pre.get(c.symbol) or {}).get("move_pct")} for c in d.companies],
                "status": "waiting", "statusText": "", "detail": "", "symbol": "", "record": _record(st)}
        if b is None:
            card["statusText"] = "waiting for 8:30" if view.get("next") else "no research"
        else:
            late = b["state"] == "answered" and not b["on_time"]
            if b["state"] == "researching":
                started = from_iso(rq["first_sent_at"]) if rq and rq["first_sent_at"] else None
                mins = int((now - started).total_seconds() // 60) if started else 0
                if b["missing_at_cutoff"]:
                    card.update(status="missing", statusText="MISSING · still researching after the deadline")
                else:
                    card.update(status="researching", statusText=f"researching · {mins} min" if started else "researching")
            elif b["state"] in ("missing", "failed"):
                card.update(status="missing", statusText="MISSING", detail=b["validation_note"] or "")
            elif late:
                card.update(status="late", statusText=f"LATE · arrived {_hm(b['received_at'])} (not used)")
            elif not b["valid"]:
                card.update(status="unverified", statusText=f"{b['decision'] or 'answer'} NOT VERIFIED",
                            detail=b["validation_note"] or "")
            elif b["decision"] == "PASS":
                card.update(status="pass", statusText="PASS")
            else:
                card.update(status="pick", statusText=f"PICK {b['symbol']}")
            if b["state"] == "answered":
                card.update(
                    decision=b["decision"] or "", symbol=b["symbol"] or "", whatChanged=b["what_changed"] or "",
                    scope=b["scope"] or "", affected=json.loads(b["affected"] or "[]"),
                    alreadyMoved=b["already_moved"] or "", whyRemains=b["why_remains"] or "",
                    maxEntry=b["max_entry_price"], stopPct=b["stop_loss_pct"], confidence=b["confidence"],
                    peerRead=b["peer_read"] or "", sourceUrl=b["source_url"] or "", sourceTitle=b["source_title"] or "",
                    sourcePublished=_stamp(b["source_published_at"]), receivedAt=_hm(b["received_at"]),
                    responseMin=round((rq["response_seconds"] or 0) / 60, 1) if rq else None,
                    hostMovePct=(pre.get(b["symbol"]) or {}).get("move_pct") if b["symbol"] else None,
                    validationNote=b["validation_note"] or "")
                if late and not card.get("detail"):
                    card["detail"] = "arrived after the deadline, so the lead never saw it"
            card["leadChoice"] = b["lead_choice"] or ""
            card["leadReason"] = b["lead_reason"] or ""
            card["shadowPct"] = b["shadow_pct"]
            card["basketPct"] = b["basket_pct"]
            p = pos.get(b["symbol"]) if b["symbol"] else None
            if p is not None:
                card["position"] = _position(p)
        if rq is not None:
            card["tokens"] = (rq["prompt_tokens"] or 0) + (rq["completion_tokens"] or 0)
            card["costUsd"] = rq["cost_usd"]
            if rq["error"] and card["status"] == "missing":
                card["detail"] = card["detail"] or rq["error"]
        view["desks"].append(card)

    # ---- the lead
    if row:
        dec = json.loads(row["decision_json"] or "{}")
        ls = row["lead_status"]
        lead = {"status": ls or "waiting", "note": row["lead_note"] or "", "summary": dec.get("summary") or "",
                "decidedAt": _hm(row["decided_at"]), "fillsLabel": _fills_label(row["fills_label"], row["fills_account"]),
                "fillsReal": row["fills_kind"] == "alpaca_paper", "passed": dec.get("passed") or [], "buys": []}
        lead["statusText"] = {
            None: f"decides at the open ({_fmt(from_iso(row['open_at']).astimezone(ET))} New York)",
            "sent": "deciding now", "answered": "decided · placing orders", "executing": "placing orders",
            "executed": "decided", "no_nominations": "cash · no timely nomination",
            "late": "cash · the lead answered too late", "failed": "cash · no answer from StarNet",
            "skipped": "cash · StockPilot wasn't running at the open"}.get(ls, ls or "")
        if ls == "sent" and "lead" in busy:
            started = from_iso(reqs["lead"]["first_sent_at"]) if reqs.get("lead") and reqs["lead"]["first_sent_at"] else None
            if started:
                lead["statusText"] = f"deciding now · {int((now - started).total_seconds())} s"
        for b in dec.get("buys") or []:
            p = pos.get(b["symbol"])
            item = {"symbol": b["symbol"], "asked": b.get("dollars"), "reason": b.get("reason") or "",
                    "stopPct": b.get("stop_loss_pct"), "targetPct": b.get("target_pct")}
            if p is not None:
                item.update(_position(p))
            lead["buys"].append(item)
        if ls == "executed" and not lead["buys"]:
            lead["statusText"] = "cash · the lead chose not to trade"
        view["lead"] = lead

    # ---- the day's result
    if row and row["result_json"]:
        r = json.loads(row["result_json"])
        sc = r.get("scanner") or {}
        view["result"] = {"final": True, "netUsd": _money(r.get("net_usd")), "tradingUsd": _money(r.get("trading_usd")),
                          "grossUsd": _money(r.get("gross_usd")), "feesUsd": _money(r.get("fees_usd")),
                          "spreadUsd": _money(r.get("spread_usd")), "modelCostUsd": _money(r.get("model_cost_usd")),
                          "modelKnown": bool(r.get("model_cost_known")), "tokens": r.get("tokens") or 0,
                          "baselineUsd": _money(r.get("baseline_usd")),
                          "baselineLabel": (r.get("baseline_label") or "") + (
                              f"; not scored: no fresh quote for {', '.join(r['stale_quotes'])}"
                              if r.get("stale_quotes") else ""),
                          "scannerNetUsd": _money(sc.get("net_usd")), "scannerTrades": sc.get("trades"),
                          "fillsLabel": _fills_label(r.get("fills_label"), r.get("fills_account")),
                          "tradingPct": (r["trading_usd"] / r["deployed_usd"] * 100) if r.get("deployed_usd") else None,
                          "baselinePct": (r["baseline_usd"] / r["baseline_dollars"] * 100)
                          if r.get("baseline_usd") is not None and r.get("baseline_dollars") else None,
                          "deployedUsd": _money(r.get("deployed_usd"))}
    elif row and pos:
        live = sum((p["realized_pnl"] or 0) for p in pos.values() if p["status"] == "closed")
        view["result"] = {"final": False, "tradingUsd": _money(live)}

    # ---- the portfolio and the record over time
    if db is not None:
        start = sec.starting_capital
        realized = float(db.scalar("SELECT SUM(realized_pnl) FROM sector_positions WHERE status='closed'", (), 0.0))
        view["portfolio"] = {"start": start, "equity": start + realized, "realized": realized}
        hist = []
        for d in db.query("SELECT * FROM sector_days WHERE status='closed' ORDER BY day DESC LIMIT 15"):
            r = json.loads(d["result_json"] or "{}")
            bs = {b["desk"]: b for b in db.query("SELECT * FROM sector_briefs WHERE day=?", (d["day"],))}
            bought = [p["symbol"] for p in db.query("SELECT symbol FROM sector_positions WHERE day=? AND status='closed'",
                                                    (d["day"],))]
            hist.append({"day": d["day"], "dayLabel": f"{date.fromisoformat(d['day']):%a %b} {date.fromisoformat(d['day']).day}",
                         "calls": " · ".join(_call(bs.get(x.id)) for x in DESKS), "bought": ", ".join(bought) or "cash",
                         "tradingUsd": _money(r.get("trading_usd")), "netUsd": _money(r.get("net_usd")),
                         "baselineUsd": _money(r.get("baseline_usd")),
                         "scannerNetUsd": _money((r.get("scanner") or {}).get("net_usd"))})
        view["history"] = hist
        view["agents"] = [dict(desk_stats(db, d.id), name=d.name, id=d.id) for d in DESKS]
        tot = {"trading": sum(h["tradingUsd"] or 0 for h in hist), "scanner": sum(h["scannerNetUsd"] or 0 for h in hist),
               "baseline": sum(h["baselineUsd"] or 0 for h in hist), "days": len(hist)}
        view["totals"] = tot

    # ---- keep the computer awake overnight before research (idle sleep would mean no research at all)
    nxt_research = _at(upcoming.day, sec.research_time_et) if upcoming is not None else None
    view["keepAwake"] = bool(sec.enabled and (
        (row is not None and view["isToday"] and row["status"] != "closed")
        or (nxt_research is not None and timedelta(0) <= nxt_research - now <= timedelta(hours=16))))

    # ---- one line for the top of the section
    view["headline"], view["detail"] = _headline(view, row, now)
    return view


def _call(b) -> str:
    if b is None:
        return "—"
    if b["state"] != "answered":
        return "missing"
    if not b["on_time"]:
        return "late"
    if not b["valid"]:
        return "unverified"
    return b["symbol"] if b["decision"] == "PICK" else "pass"


def _record(st: dict) -> str:
    if not st or not st.get("days"):
        return "no record yet"
    parts = [f"{st['days']} day{'s' if st['days'] != 1 else ''}", f"{st['picks']} pick{'s' if st['picks'] != 1 else ''}",
             f"{st['passes']} pass"]
    if st.get("no_brief"):
        parts.append(f"{st['no_brief']} missed the deadline")
    if st.get("scored"):
        parts.append(f"beat its sector {st['beat']}/{st['scored']}")
    if st.get("bought"):
        parts.append(f"{'+' if st['bought_usd'] >= 0 else '−'}${abs(st['bought_usd']):.2f} when bought")
    return " · ".join(parts)


def _stamp(iso: Optional[str]) -> str:
    t = from_iso(iso)
    if t is None:
        return ""
    ny = t.astimezone(ET)
    return f"{ny:%b} {ny.day}, {_fmt(ny)} New York"


def _fills_label(label: Optional[str], account: Optional[str]) -> str:
    if label and account and account != "simulated":
        return f"{label} · account …{account[-4:]}"
    return label or ""


def _position(p: dict) -> dict:
    return {"status": p["status"], "qty": p["qty"] or 0.0, "entry": p["entry_price"], "entryAt": _hm(p["entry_time"]),
            "exit": p["exit_price"], "exitAt": _hm(p["exit_time"]), "exitReason": p["exit_reason"] or "",
            "pnl": p["realized_pnl"], "fees": p["fees"] or 0.0, "spread": p["spread_cost"] or 0.0,
            "dollars": (p["qty"] or 0) * (p["entry_price"] or 0) or p["planned_dollars"],
            "note": p["note"] or "", "sizeNote": p["size_note"] or "", "stop": p["stop_price"], "target": p["target_price"],
            "fills": p["fills_kind"]}


def _headline(view: dict, row, now: datetime) -> tuple[str, str]:
    if not view["enabled"]:
        return "sector agents are off", "turn them on in settings → sector agents. they need StarNet running."
    if row is None or (view.get("next") and not view.get("isToday")):
        n = view.get("next") or {}
        if row is not None and row["status"] == "closed" and n:
            return (f"{view['dayLabel']}: day closed · next research {n.get('dayLabel', '')}",
                    f"research starts {n.get('research', '')}")
        return (f"next research: {n.get('dayLabel', '')}", f"starts {n.get('research', '')} · briefs due {n.get('deadline', '')}")
    st = row["status"]
    if st == "researching":
        return "researching before the open", f"briefs due {_both(from_iso(row['deadline_at']))}"
    if st in ("briefs_closed", "missed"):
        return "briefs are in · the lead decides at the open", _both(from_iso(row["open_at"]))
    if st == "deciding":
        return "the lead is deciding", "with the timely briefs and live bid/ask"
    if st in ("decided", "trading"):
        return "trading the day's picks", f"everything is sold by {_both(from_iso(row['flatten_at']))}"
    if st == "closed":
        return "day closed", "the result below stays until the next session"
    return st, ""
