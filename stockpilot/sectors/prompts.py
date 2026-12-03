"""What each StarNet agent is asked, the JSON it must answer with, and StockPilot's own check of that answer."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from ..clock import ET
from ..starnet.newscheck import _link, _parse_time, _text, parse_answer
from ..storage.db import to_iso
from .coverage import DESKS, Desk

# ---------------------------------------------------------------------------------------------- research brief
BRIEF_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["decision", "symbol", "what_changed", "scope", "affected", "source_url", "source_title",
                 "source_published_at", "already_moved", "why_opportunity_remains", "max_entry_price",
                 "stop_loss_pct", "confidence", "peer_read"],
    "properties": {
        "decision": {"type": "string", "enum": ["PICK", "PASS"]},
        "symbol": {"type": ["string", "null"], "description": "one of your four tickers, or null on PASS"},
        "what_changed": {"type": "string", "description": "the new fact since yesterday's close, in 1-3 sentences"},
        "scope": {"type": "string", "enum": ["company", "group", "none"],
                  "description": "does the event affect one company, or the whole group?"},
        "affected": {"type": "array", "items": {"type": "string"}, "description": "tickers the event affects"},
        "source_url": {"type": ["string", "null"], "description": "the PRIMARY source you opened (company release, "
                                                                 "SEC filing, regulator), not a news summary"},
        "source_title": {"type": ["string", "null"]},
        "source_published_at": {"type": ["string", "null"],
                                 "description": "publication time with UTC offset, e.g. 2026-12-03T07:00:00-05:00"},
        "already_moved": {"type": "string", "description": "how much the stock has already moved premarket"},
        "why_opportunity_remains": {"type": "string"},
        "max_entry_price": {"type": ["number", "null"], "description": "the highest price you would pay today"},
        "stop_loss_pct": {"type": ["number", "null"], "description": "where the idea is wrong, % below entry"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "peer_read": {"type": "string", "description": "relevant peer or industry news you checked"},
    },
}

BRIEF_SYSTEM = """You are StockPilot's {name} research agent. You cover exactly four companies, permanently:
{companies}

Every trading morning you get the overnight situation and premarket prices. Your job: decide whether ONE of your
four stocks has a real, new, verifiable reason to move today that the market has not fully priced in yet, and
nominate it with a hard price limit - or PASS. A PASS is a good answer when nothing new happened or the move is
already done. You compete with two other desks for at most two slots in a small paper portfolio; a lead agent
reads your brief at 9:30 New York time and decides.

How to research (use your web tools):
1. Overnight and premarket: the companies' own releases ({ir_sites}), SEC EDGAR 8-K/6-K filings, regulator releases.
2. Previous guidance: what each company last guided to, so you can say whether today's news beats or misses it.
3. Peers and the group: {peers}.
   Group-wide drivers: {group}. Company-specific drivers: {company}.
4. Say plainly whether the event affects ONE company or the WHOLE group. A group-wide move (oil, yields, export
   rules) is usually priced into all four at once; a company-specific surprise is where a single pick can work.
5. Verify the primary source yourself: open it, check that it really says what you claim, and copy its exact
   publication time with the UTC offset. A headline you did not open is not a source. If you cannot verify a
   primary source, PASS.
6. Look at how much the stock has already moved premarket. Explain why an opportunity may remain, or PASS.
7. max_entry_price is binding: StockPilot will never pay more than this. stop_loss_pct is where you are wrong.

Your own record is included below the market data. Learn from it: if your picks keep fading after a big premarket
move, raise your bar.

Answer with the JSON object only, matching the schema. Times in ISO 8601 with offset. Use null, never the text
"null", for anything you do not have."""


def _desk_lines(desk: Desk) -> str:
    return "\n".join(f"- {c.symbol}: {c.name}" for c in desk.companies)


def brief_system(desk: Desk) -> str:
    return BRIEF_SYSTEM.format(name=desk.name.lower(), companies=_desk_lines(desk),
                               ir_sites=", ".join(c.ir for c in desk.companies), peers=desk.peers,
                               group=desk.group_drivers, company=desk.company_drivers)


def premarket_table(rows: list[dict]) -> str:
    out = ["ticker | prev close | latest | change | latest at (NY) | bid / ask"]
    for r in rows:
        if r.get("price") is None:
            out.append(f"{r['symbol']} | no premarket data")
            continue
        chg = f"{r['move_pct']:+.2f}%" if r.get("move_pct") is not None else "n/a"
        ba = f"{r['bid']:.2f} / {r['ask']:.2f}" if r.get("bid") and r.get("ask") else "no quote"
        out.append(f"{r['symbol']} | {r['prev_close']:.2f} | {r['price']:.2f} | {chg} | {r.get('time_et') or '?'} | {ba}")
    return "\n".join(out)


def brief_user(desk: Desk, now: datetime, deadline: datetime, open_at: datetime, premarket: list[dict],
               history: list[str], early_close: Optional[datetime]) -> str:
    et = now.astimezone(ET)
    lines = [
        f"Desk: {desk.name}. Today: {et:%A %Y-%m-%d}. Research started {et:%H:%M} New York time "
        f"({now.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}).",
        f"Your brief must arrive by {deadline.astimezone(ET):%H:%M} New York time; later briefs are shown as late and "
        f"not used. The market opens at {open_at.astimezone(ET):%H:%M}"
        + (f" and closes EARLY at {early_close.astimezone(ET):%H:%M} today." if early_close else "."),
        "Only information published before you answer counts.",
        "",
        "Premarket prices (StockPilot's feed; thin premarket trading can be stale - check the time column):",
        premarket_table(premarket),
        "",
        "Your earlier calls and what happened (most recent first):",
    ]
    lines += history or ["(none yet - this is your first session)"]
    lines += ["", "Research now and answer with the JSON brief."]
    return "\n".join(lines)


def research_body(model: str, system: str, user: str) -> dict:
    return {"model": model or "starnet-agent", "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "sector_brief", "schema": BRIEF_SCHEMA}}}


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace("$", "").replace(",", "").strip())
        except ValueError:
            return None
    return None


def validate_brief(data: dict, desk: Desk, received_at: datetime, max_age_hours: int,
                   last_price: Optional[float]) -> dict:
    """StockPilot's own check of a brief. A PICK that fails is kept on screen as 'unverified' and is NOT sent to the
    lead. Returns the normalized fields + {valid, note}."""
    decision = str(data.get("decision") or "").strip().upper()
    sym = _text(data.get("symbol")).upper() or None
    pub, precise = _parse_time(_text(data.get("source_published_at")))
    affected = [str(a).upper().strip() for a in (data.get("affected") or []) if isinstance(a, str) and a.strip()]
    conf = _num(data.get("confidence"))
    out = {
        "decision": decision if decision in ("PICK", "PASS") else "", "symbol": sym,
        "what_changed": _text(data.get("what_changed"))[:800],
        "scope": (_text(data.get("scope")).lower() or "none")[:20], "affected": affected[:12],
        "source_url": _link(data.get("source_url")), "source_title": _text(data.get("source_title"))[:300],
        "source_published_at": to_iso(pub) if pub else None,
        "already_moved": _text(data.get("already_moved"))[:400],
        "why_remains": _text(data.get("why_opportunity_remains"))[:800],
        "max_entry_price": _num(data.get("max_entry_price")), "stop_loss_pct": _num(data.get("stop_loss_pct")),
        "confidence": max(0.0, min(1.0, conf)) if conf is not None else None,
        "peer_read": _text(data.get("peer_read"))[:600], "valid": True, "note": "",
    }
    if out["decision"] == "":
        out.update(valid=False, note=f"unrecognized decision {decision!r}")
        return out
    if out["decision"] == "PASS":
        out["symbol"] = None
        return out
    problems = []
    if sym not in desk.symbols:
        problems.append(f"{sym or 'no ticker'} is not one of this desk's companies")
    if not out["source_url"]:
        problems.append("no primary source link")
    if pub is None:
        problems.append("no publication time")
    elif pub > received_at + timedelta(minutes=1):
        problems.append("source dated after the brief arrived")
    elif not precise:
        problems.append("publication time has no time zone, so it can't be verified")
    elif received_at - pub > timedelta(hours=max_age_hours):
        problems.append(f"source older than {max_age_hours} hours")
    mx = out["max_entry_price"]
    if mx is None or mx <= 0:
        problems.append("no highest price to pay")
    elif last_price and not (0.75 * last_price <= mx <= 1.25 * last_price):
        problems.append(f"highest price ${mx:.2f} is far from the market (${last_price:.2f})")
    if not out["what_changed"]:
        problems.append("doesn't say what changed")
    if problems:
        out.update(valid=False, note="not verified: " + "; ".join(problems))
    return out


# ---------------------------------------------------------------------------------------------- lead decision
LEAD_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["decision", "buys", "passed", "summary"],
    "properties": {
        "decision": {"type": "string", "enum": ["TRADE", "CASH"]},
        "buys": {"type": "array", "maxItems": 2, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["symbol", "dollars", "stop_loss_pct", "target_pct", "reason"],
            "properties": {"symbol": {"type": "string"}, "dollars": {"type": "number"},
                           "stop_loss_pct": {"type": "number"}, "target_pct": {"type": "number"},
                           "reason": {"type": "string"}}}},
        "passed": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["symbol", "reason"],
            "properties": {"symbol": {"type": "string"}, "reason": {"type": "string"}}}},
        "summary": {"type": "string"},
    },
}

LEAD_SYSTEM = """You are StockPilot's lead trader for a small PAPER-money day-trading portfolio. Three research
agents (semiconductors, banks, airlines) researched before the open and each nominated at most one stock, with a
verified primary source and the highest price they would pay. You see their briefs and the live bid/ask now.

Decide: buy up to {max_names} of the nominated stocks, or hold cash. Cash is a good answer when the edge is gone
(the premarket move already priced the news, the ask is near the agent's limit, the spread is wide) or when two
picks are really the same bet. Positions are closed before the session ends; this is one day only.

Size each buy in dollars within the limits given. stop_loss_pct and target_pct are % from your entry. Give a short
reason for every buy and for every nomination you pass on. Do not use tools; decide from what is in front of you
and answer quickly with the JSON object only."""


def lead_user(now: datetime, noms: list[dict], limits: dict, records: dict[str, str]) -> str:
    et = now.astimezone(ET)
    lines = [f"Now: {et:%A %Y-%m-%d %H:%M:%S} New York time. The market is open.",
             f"Portfolio cash: ${limits['cash']:.2f}. Limits: at most {limits['max_names']} buys; "
             f"each buy ${limits['min_order']:.2f} to ${limits['max_position']:.2f}; a stop-out may lose at most "
             f"${limits['max_risk']:.2f} per buy; stop between {limits['min_stop']:.1f}% and {limits['max_stop']:.1f}%.",
             "", "Nominations:"]
    if not noms:
        lines.append("(none arrived on time - hold cash)")
    for n in noms:
        q = n.get("quote") or {}
        lines += [
            f"## {n['symbol']} ({n['desk_name']}) - agent confidence {n.get('confidence') if n.get('confidence') is not None else 'n/a'}",
            (f"Live now: bid {q.get('bid') or 0:.2f} / ask {q.get('ask') or 0:.2f} (spread {q.get('spread_bps') or 0:.0f} bps); "
             if q.get("fresh", True) and q.get("ask") else
             f"Live quote: NOT AVAILABLE ({q.get('stale_note') or 'no quote'}); StockPilot will only buy at a fresh quote. ")
            + f"previous close {n.get('prev_close') or 0:.2f}; change since close {n.get('move_now_pct') or 0:+.2f}%.",
            f"Agent's highest price: {n['max_entry_price']:.2f}. Agent's stop: "
            f"{(str(n['stop_loss_pct']) + '%') if n.get('stop_loss_pct') else 'not given'}.",
            f"What changed ({n.get('scope')}; affects {', '.join(n.get('affected') or []) or n['symbol']}): {n['what_changed']}",
            f"Already moved: {n.get('already_moved') or 'n/a'}",
            f"Why an opportunity may remain: {n.get('why_remains') or 'n/a'}",
            f"Source: {n.get('source_title') or ''} {n.get('source_url')} (published {n.get('source_published_at')})",
            f"Peers: {n.get('peer_read') or 'n/a'}",
            f"This agent's record: {records.get(n['desk'], 'no record yet')}",
            ""]
    lines.append("Answer with the JSON decision.")
    return "\n".join(lines)


def lead_body(model: str, max_names: int, user: str) -> dict:
    return {"model": model or "starnet-agent", "stream": False,
            "messages": [{"role": "system", "content": LEAD_SYSTEM.format(max_names=max_names)},
                         {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "lead_decision", "schema": LEAD_SCHEMA}}}


def validate_lead(data: dict, nominated: set[str], max_names: int) -> dict:
    decision = str(data.get("decision") or "").strip().upper()
    buys, passed, notes, seen = [], [], [], set()
    for b in data.get("buys") or []:
        if not isinstance(b, dict):
            continue
        sym = _text(b.get("symbol")).upper()
        if sym not in nominated:
            notes.append(f"ignored {sym or '?'}: not a timely nomination")
            continue
        if sym in seen:
            continue
        if len(buys) >= max_names:
            notes.append(f"ignored {sym}: more than {max_names} buys")
            continue
        seen.add(sym)
        buys.append({"symbol": sym, "dollars": _num(b.get("dollars")) or 0.0,
                     "stop_loss_pct": _num(b.get("stop_loss_pct")), "target_pct": _num(b.get("target_pct")),
                     "reason": _text(b.get("reason"))[:600]})
    for p in data.get("passed") or []:
        if isinstance(p, dict) and _text(p.get("symbol")):
            passed.append({"symbol": _text(p.get("symbol")).upper(), "reason": _text(p.get("reason"))[:600]})
    if decision == "CASH":
        if buys:
            notes.append("said CASH but listed buys: treated as cash")
        buys = []
    elif decision != "TRADE":
        notes.append(f"unrecognized decision {decision!r}: treated as cash")
        buys = []
    return {"decision": "TRADE" if buys else "CASH", "buys": buys, "passed": passed,
            "summary": _text(data.get("summary"))[:800], "note": "; ".join(notes)}


__all__ = ["BRIEF_SCHEMA", "LEAD_SCHEMA", "brief_system", "brief_user", "research_body", "validate_brief",
           "lead_user", "lead_body", "validate_lead", "parse_answer", "premarket_table", "DESKS", "json"]
