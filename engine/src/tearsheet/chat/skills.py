"""The ready-made questions ("skills"): each is a fixed plan, so no planning call is made, and a
line or two that tells the writer how to set the answer out."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tearsheet.chat.names import Names
from tearsheet.chat.plan import Plan, _terms_of


@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    about: str
    # How many companies it needs, and whether it needs a subject in words.
    least: int
    most: int
    subject: str | None  # what to ask for, or None
    guide: str = ""


SKILLS = (
    Skill(
        "changed",
        "What changed since my last report",
        "The two latest reports on a company, side by side.",
        1,
        1,
        None,
        "Say first what changed most between the two reports, then what drove it, then what stayed"
        " the same. Show the table of changes.",
    ),
    Skill(
        "should_i_buy",
        "Should I buy it?",
        "The rating from the rules, both sides, and what would change it.",
        1,
        4,
        None,
    ),
    Skill(
        "compare",
        "Compare companies",
        "Two to six companies side by side.",
        2,
        6,
        None,
        "Say first where the companies differ most. Show the table of key figures, then take"
        " growth, profit, price and risk in turn, a point each, naming each company. Show the chart"
        " of the past year. Don't say which is better.",
    ),
    Skill(
        "search",
        "Search the filings",
        "What companies say about a subject in their SEC filings.",
        0,
        25,
        "What to search for",
        "Say first how many of the companies found say something about it and what they have in"
        " common, then what each one says, naming it. Show the filing page of the clearest one.",
    ),
    Skill(
        "explain",
        "Explain this number",
        "What a number means and where it comes from.",
        1,
        1,
        "Which number",
        "Say first what the number is for this company and how it is worked out from the figures"
        " given, then in a general line what it means, then how it sits beside what the report"
        " says.",
    ),
    Skill(
        "watchlist",
        "What’s new on my watchlist",
        "Prices, alerts and reports for the companies you watch.",
        0,
        0,
        None,
        "Say first which companies moved most since their report and which alerts fired, then"
        " which have an old report or none. Show the watchlist's table.",
    ),
)
BY_ID = {s.id: s for s in SKILLS}


class SkillNeeds(ValueError):
    """A skill was started without what it needs; the message says what."""


def _measures_in(text: str) -> list[str]:
    """The saved measures a phrase names."""
    from tearsheet.chat.lookups import LEVELS, MEASURES

    said = text.casefold()
    also = {
        "roic": "return_on_invested_capital",
        "roe": "return_on_equity",
        "margin": "operating_margin",
        "score": "score_percentile",
        "percentile": "score_percentile",
        "estimate": "estimate_gap",
        "estimated value": "estimate_gap",
        "fcf": "free_cash_flow_yield",
        "debt": "net_debt_to_ebitda",
    }
    found = [
        k
        for k, label in {**MEASURES, **LEVELS}.items()
        if label.split(" (")[0].casefold() in said or k.replace("_", " ") in said
    ]
    return found or [v for k, v in also.items() if k in said][:2]


def plan_for(skill: Skill, ciks: Sequence[int], subject: str, names: Names) -> Plan:
    if len(ciks) < skill.least:
        raise SkillNeeds(
            "Choose a company first."
            if skill.least == 1
            else f"Choose at least {skill.least} companies."
        )
    if len(ciks) > skill.most > 0:
        raise SkillNeeds(f"Choose at most {skill.most}.")
    if skill.subject and not subject.strip():
        raise SkillNeeds(f"{skill.subject}? Type it first.")
    plan = Plan(ciks=list(ciks), scope="named" if ciks else "index")
    if skill.id == "should_i_buy":
        plan.kind, plan.side = "advice", "Buy"
    elif skill.id == "changed":
        plan.lookups = ["changes", "prices"]
        plan.span = "year"
    elif skill.id == "compare":
        plan.lookups = ["overview", "metrics", "history", "report_section"]
        plan.items, plan.by = ["revenue", "operating_income"], "year"
        plan.measures = [
            "operating_margin",
            "return_on_invested_capital",
            "earnings_yield",
            "free_cash_flow_yield",
            "momentum_12m",
            "net_debt_to_ebitda",
            "score_percentile",
        ]
        plan.sections = ["business", "risks"]
    elif skill.id == "search":
        plan.lookups = ["search_filings"]
        parts = [p.strip() for p in subject.split(",") if p.strip()]
        plan.terms = (
            parts[:10] if len(parts) > 1 or len(subject.split()) <= 3 else _terms_of(subject)
        )
        plan.terms = plan.terms or [subject.strip()[:60]]
    elif skill.id == "explain":
        plan.measures = _measures_in(subject)
        plan.lookups = ["metrics", "rating_rules", "report_section"]
        plan.sections = ["score", "valuation"]
        plan.inputs = True
    elif skill.id == "watchlist":
        plan.scope = "watchlist"
        plan.lookups = ["watchlist"]
    return plan
