"""The three research desks and what each one permanently covers. Built in, so nobody has to write prompts."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Company:
    symbol: str
    name: str
    ir: str          # where the company's own releases are published


@dataclass(frozen=True)
class Desk:
    id: str
    name: str
    session_id: str           # X-StarNet-Session-Id: one persistent StarNet agent per desk
    companies: tuple[Company, ...]
    context_etf: str          # a sector ETF quoted next to the four names (context only, never traded)
    group_drivers: str        # what tends to move the whole group at once
    company_drivers: str      # what tends to move one name only
    peers: str                # outside companies whose news often spills over

    @property
    def symbols(self) -> list[str]:
        return [c.symbol for c in self.companies]


DESKS: tuple[Desk, ...] = (
    Desk(
        id="semis", name="Semiconductors", session_id="stockpilot-semis",
        companies=(
            Company("NVDA", "NVIDIA", "investor.nvidia.com"),
            Company("AMD", "Advanced Micro Devices", "ir.amd.com"),
            Company("AVGO", "Broadcom", "investors.broadcom.com"),
            Company("MU", "Micron Technology", "investors.micron.com"),
        ),
        context_etf="SMH",
        group_drivers="export-control rules and China licensing, hyperscaler capex guidance, TSMC monthly sales, "
                      "memory/DRAM contract pricing, semiconductor tariff news, broad tech futures",
        company_drivers="earnings and guidance, product launches or delays, large customer wins or losses, "
                        "M&A, analyst initiations with new data, SEC 8-K filings",
        peers="TSMC (TSM), ASML, Intel (INTC), Qualcomm (QCOM), Marvell (MRVL), Samsung, SK Hynix, "
              "Microsoft/Alphabet/Amazon/Meta capex comments",
    ),
    Desk(
        id="banks", name="Banks", session_id="stockpilot-banks",
        companies=(
            Company("JPM", "JPMorgan Chase", "jpmorganchase.com/ir"),
            Company("BAC", "Bank of America", "investor.bankofamerica.com"),
            Company("WFC", "Wells Fargo", "wellsfargo.com/about/investor-relations"),
            Company("C", "Citigroup", "citigroup.com/global/investors"),
        ),
        context_etf="KBE",
        group_drivers="Treasury yields and the yield curve, Fed speakers and minutes, CPI/jobs data at 8:30 ET, "
                      "capital rules (Basel endgame, stress tests), credit quality news, regional-bank stress",
        company_drivers="earnings, investor-day targets, regulatory orders or consent-order changes, buybacks and "
                        "dividends, litigation, executive changes, SEC 8-K filings",
        peers="Goldman Sachs (GS), Morgan Stanley (MS), regional banks (KRE), card issuers, the Federal Reserve "
              "and OCC/FDIC releases",
    ),
    Desk(
        id="airlines", name="Airlines", session_id="stockpilot-airlines",
        companies=(
            Company("DAL", "Delta Air Lines", "ir.delta.com"),
            Company("UAL", "United Airlines", "ir.united.com"),
            Company("AAL", "American Airlines", "americanairlines.gcs-web.com"),
            Company("LUV", "Southwest Airlines", "southwestairlinesinvestorrelations.com"),
        ),
        context_etf="JETS",
        group_drivers="jet fuel and crude oil, TSA throughput, FAA/air-traffic-control disruptions, storms and "
                      "outages, labor contracts across the industry, travel-demand data, a peer's guidance cut",
        company_drivers="earnings and unit-revenue (TRASM/RASM) guidance, fleet and delivery news (Boeing, Airbus), "
                        "IT outages, labor deals, activist stakes, SEC 8-K filings",
        peers="Alaska Air (ALK), JetBlue (JBLU), Boeing (BA), Airbus, oil futures, hotel and booking companies",
    ),
)

DESK_BY_ID = {d.id: d for d in DESKS}
ALL_SYMBOLS: list[str] = [s for d in DESKS for s in d.symbols]
LEAD_SESSION_ID = "stockpilot-lead"


def desk_of(symbol: str) -> Desk | None:
    for d in DESKS:
        if symbol in d.symbols:
            return d
    return None
