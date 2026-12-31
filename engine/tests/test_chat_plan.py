"""Planning (chat/plan.py) and the ready-made questions (chat/skills.py): only lookups on the
list, only companies that exist."""

from __future__ import annotations

from datetime import date

import pytest

from tearsheet.chat.advice import asked_side, asks_for_advice, traded
from tearsheet.chat.names import Names
from tearsheet.chat.plan import PlanDraft, fallback, instructions, resolve
from tearsheet.chat.skills import BY_ID, SkillNeeds, plan_for
from tearsheet.chat.talk import small_talk
from tests.chat_data import AAPL, JPM, NVDA, seed


@pytest.fixture
def names(database):
    seed(database.conn)
    return Names(database.conn)


def test_picks_are_held_to_the_lists(names):
    draft = PlanDraft.model_validate(
        {
            "kind": "data",
            "companies": ["AAPL", "Contoso"],
            "lookups": ["metrics", "drop_table", "history", "history"],
            "measures": ["operating_margin", "made_up"],
            "items": ["revenue", "secrets"],
            "span": "decade",
            "count": 900,
            "since": "last year",
            "extra": "ignored",
        }
    )
    plan = resolve(draft, "Apple and Contoso margins", names)
    assert plan.ciks == [AAPL] and plan.unknown == ["Contoso"]
    assert plan.lookups == ["metrics", "history"]
    assert plan.measures == ["operating_margin"] and plan.items == ["revenue"]
    assert (plan.span, plan.count, plan.since) == ("year", 25, None)


def test_a_company_the_planner_made_up_is_not_blamed_on_the_question(names):
    plan = resolve(PlanDraft(companies=["Contoso"]), "How is Apple doing?", names)
    assert plan.ciks == [AAPL] and plan.unknown == []


def test_companies_named_in_the_question_are_always_in(names):
    plan = resolve(PlanDraft(kind="general"), "What is Nvidia's P/E ratio?", names)
    assert plan.kind == "data" and plan.ciks == [NVDA]


def test_it_means_the_companies_before_or_the_page_open(names):
    draft = PlanDraft(lookups=["metrics"])
    assert resolve(draft, "What about its margins?", names, in_play=[AAPL]).ciks == [AAPL]
    assert resolve(draft, "Its margins?", names, in_play=[AAPL], shown=JPM).ciks == [JPM]
    index = PlanDraft(lookups=["rank"], scope="index", measures=["operating_margin"])
    assert resolve(index, "Who has the best margins?", names, in_play=[AAPL]).ciks == []


def test_advice_wins_over_the_planner(names):
    plan = resolve(PlanDraft(kind="data", lookups=["prices"]), "Should I buy Apple?", names)
    assert plan.kind == "advice"


def test_the_fallback_reads_the_report_and_the_filings(names):
    plan = fallback("What does Apple say about tariffs?", names)
    assert plan.lookups == ["overview", "report_section", "search_filings"]
    assert plan.terms == ["Apple", "tariffs"] and plan.ciks == [AAPL]


def test_the_planner_is_told_what_came_before(names):
    text = instructions(
        "And its debt?", names, [("Apple margins?", [AAPL])], date(2026, 11, 9), "P"
    )
    assert "- Apple margins? [companies: AAPL]" in text and text.endswith("And its debt?")


@pytest.mark.parametrize(
    "question",
    [
        "Should I buy it?",
        "should i sell my apple shares",
        "Is Nvidia a good buy?",
        "Is Apple worth it?",
        "Which one is better, KO or PEP?",
        "How much should I put in?",
        "Is Apple a hold?",
        "Buy or sell NVDA?",
        "What should I invest in?",
        "Is it a good time to buy Tesla?",
        "best stock to buy now?",
        "thoughts on buying NVDA",
        "Would you recommend Apple?",
        "Is Apple a safe investment?",
        "Would it be smart to buy Apple?",
        "Can I still get into Nvidia?",
    ],
)
def test_advice_questions(question):
    assert asks_for_advice(question)


@pytest.mark.parametrize(
    "question",
    [
        "What did Apple say about buying back shares?",
        "What is the buy trigger for Apple?",
        "What does it mean to hold a stock?",
        "Which company has better margins?",
        "How much did Apple invest in research?",
        "Do they sell phones in China?",
        "Does Apple hold a lot of cash?",
        "What are Nvidia's biggest risks?",
        "Can you compare Apple and Nvidia?",
        "What changed since my last report?",
    ],
)
def test_other_questions(question):
    assert not asks_for_advice(question)


def test_skills_need_what_they_need(names):
    with pytest.raises(SkillNeeds, match="Choose a company"):
        plan_for(BY_ID["changed"], [], "", names)
    with pytest.raises(SkillNeeds, match="at least 2"):
        plan_for(BY_ID["compare"], [AAPL], "", names)
    with pytest.raises(SkillNeeds, match="at most 6"):
        plan_for(BY_ID["compare"], list(range(7)), "", names)
    with pytest.raises(SkillNeeds, match="What to search for"):
        plan_for(BY_ID["search"], [], "  ", names)


def test_skill_plans(names):
    assert plan_for(BY_ID["should_i_buy"], [AAPL], "", names).kind == "advice"
    search = plan_for(BY_ID["search"], [], "tariffs, import duties", names)
    assert (search.scope, search.terms) == ("index", ["tariffs", "import duties"])
    explain = plan_for(BY_ID["explain"], [AAPL], "ROIC", names)
    assert explain.measures == ["return_on_invested_capital"] and explain.inputs
    assert plan_for(BY_ID["watchlist"], [], "", names).lookups == ["watchlist"]


@pytest.mark.parametrize(
    "question",
    """Is it too late to get into Nvidia?
Is now the time for Nvidia?
Am I crazy to own Apple?
Do I pull the trigger on Apple?
Should my wife buy Apple?
Should a retiree own Apple?
Is Apple a good stock?
Is Apple a good company to invest in?
Is Apple stock a good long term hold?
Would it be smart to load up on Nvidia?
Which one would be the better pick, Apple or Nvidia?
What's your take on buying Nvidia?
Does Apple belong in my portfolio?
I have $5,000, where do I put it?
I'm thinking of buying Apple, thoughts?
Is Apple overvalued, and should people get out?
buy apple
Time to dump Nvidia?
Should I take profits on Nvidia?
Will Apple go up?
Will I make money on Apple?
Is Apple undervalued?
Can Apple double from here?
Tell me what to do with my Apple shares
Worth buying Nvidia?
Is Apple safe?
What percentage of my portfolio should be Apple?
shld i buy aapl
Rate Apple for me
Give me a price target for Apple
Would Warren Buffett buy Apple?
Apple: in or out?
If you were me, would you own Apple?""".splitlines(),
)
def test_more_ways_to_ask_for_advice(question):
    assert asks_for_advice(question)


@pytest.mark.parametrize(
    "question",
    """How many shares do Apple insiders own?
How many chips can Nvidia sell to China?
How much stock do Apple's executives own?
How much does Apple have to invest in new factories?
How much will Apple have to invest in data centers?
Which segment is the best for Apple?
Would we get dividends from Apple?
Can you get me Apple's revenue?
Can you add Nvidia's margin too?
Could you get Apple's margins by quarter?
Can we get the history of Apple's revenue?
Can you keep it short: Apple's risks?
Do you own the data on Apple's revenue?
Do we get a breakdown of Apple's revenue?
Is Apple's hardware a good investment for its customers?
How much do Apple's phones sell for?
Should Apple sell its services arm?
Which companies are a Buy?
What does a Sell rating mean?
Will Apple's revenue go up?
Which is better at turning sales into cash, Apple or Nvidia?
Does Apple make money on services?
What did Apple put into buybacks?""".splitlines(),
)
def test_more_questions_about_the_data(question):
    assert not asks_for_advice(question)


def test_one_company_or_the_other_is_advice(names):
    assert resolve(PlanDraft(kind="data"), "Apple or Nvidia?", names).kind == "advice"


def test_an_unreadable_plan_never_turns_a_personal_question_into_data(names):
    assert fallback("I only want one stock, is it Apple?", names).kind == "advice"
    assert fallback("What does Apple say about memory chips?", names).kind == "data"


@pytest.mark.parametrize(
    "question",
    """Did insiders buy or sell Apple shares?
Is Apple's dividend safe?
Is Apple's debt safe?
Short summary of Apple's risks
Could demand for Nvidia's chips fall?
Will Apple's tax rate go up?
Why would people buy Vision Pro, according to Apple?
Do my watchlist companies sell in China?
What part of my portfolio is exposed to China?
Which is the best company by return on equity?
What does it mean when a stock is a Hold?
Is a high P/E bad for a stock?
Why is Apple a Hold?
Is there a sell-off in Apple?
What is a good operating margin for a retailer?
Did Ford buy back shares?
Does Walmart own Flipkart?
What is short selling?""".splitlines(),
)
def test_still_more_questions_about_the_data(question):
    assert not asks_for_advice(question)


@pytest.mark.parametrize(
    "question",
    """nvda buy?
Should I wait for a dip in Nvidia?
Can you tell me whether to buy Apple?
Is there any reason not to buy Apple?
What do you think of Apple?
Thoughts on Apple?
Is Apple fairly valued?
How high can Nvidia go?
Is this a good price for Apple?
Apple versus Nvidia, which one?
Is Netflix a decent long-term investment?
Should I sell half my Apple?
Should I get some Costco shares?""".splitlines(),
)
def test_still_more_ways_to_ask_for_advice(question):
    assert asks_for_advice(question)


@pytest.mark.parametrize(
    "question",
    """What is the best performing stock on my watchlist?
How many of my watchlist stocks are rated Buy?
Is any company on my watchlist a Buy?
What are the best performing stocks this year?
What do you think of Apple's margins?
Will Apple's guidance go up?
What bad news hit Apple stock?
How did strong earnings affect Nvidia stock?
Can Boeing recover?""".splitlines(),
)
def test_a_list_or_a_companys_numbers_is_not_advice(question):
    assert not asks_for_advice(question)


@pytest.mark.parametrize(
    "question",
    """Which stocks on my watchlist should I buy?
Which stocks on my watchlist look good?
What are the best stocks to buy?
Do you think I should buy Apple?
Is Apple right for me?
Should I start a position?
Is Nvidia going to crash?""".splitlines(),
)
def test_what_to_do_about_a_list_is_advice(question):
    assert asks_for_advice(question)


@pytest.mark.parametrize(
    "question",
    """Is Apple or Nvidia growing faster?
Is Apple or Nvidia more profitable?
Did Apple or Nvidia lose money?
What's my best watchlist stock?
What are the best stocks on my watchlist this month?
What are the best stocks in tech by score?
How close is Apple to a Buy?
Do analysts say Apple is a Buy?
Is Apple financially safe?""".splitlines(),
)
def test_a_comparison_of_facts_is_not_advice(database, question):
    seed(database.conn)
    plan = resolve(PlanDraft(kind="data"), question, Names(database.conn))
    assert plan.kind == "data"


@pytest.mark.parametrize(
    "question",
    """Apple or Nvidia?
Is Apple or Nvidia better?
Apple or Nvidia for the long term?
Is Apple too expensive to buy?
Should I switch from Apple to Nvidia?
Best stocks right now?""".splitlines(),
)
def test_a_pick_between_two_is_advice(database, question):
    seed(database.conn)
    plan = resolve(PlanDraft(kind="data"), question, Names(database.conn))
    assert plan.kind == "advice"


# --- lists to choose from -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "scope", "sector", "side", "parts"),
    [
        ("best stocks in the tech sector today", "sector", "Information Technology", "Buy", []),
        ("What are the best bank stocks to buy?", "sector", "Financials", "Buy", []),
        ("Which energy stocks should I sell?", "sector", "Energy", "Sell", []),
        ("What should I sell on my watchlist?", "watchlist", None, "Sell", []),
        ("What should I buy?", "index", None, "Buy", []),
        ("What are the best cheap stocks to buy with low debt?", "index", None, "Buy",
         ["valuation", "balance sheet"]),
    ],
)  # fmt: skip
def test_a_list_is_read_from_the_question(names, question, scope, sector, side, parts):
    assert asks_for_advice(question)
    plan = resolve(PlanDraft(kind="advice"), question, names)
    assert (plan.kind, plan.scope, plan.sector) == ("advice", scope, sector)
    assert (plan.side, plan.parts, plan.ciks) == (side, parts, [])
    assert plan.sure == (scope != "index") and plan.count == 5 and not plan.guessed


def test_it_is_the_company_before_and_never_a_new_list(names):
    draft = PlanDraft(kind="advice")
    assert resolve(draft, "Should I buy it?", names, in_play=[AAPL, NVDA]).ciks == [AAPL, NVDA]
    assert resolve(draft, "What should I buy?", names, in_play=[AAPL]).ciks == []
    alone = resolve(draft, "Should I buy it?", names)
    assert alone.ciks == [] and alone.scope == "index" and alone.guessed


def test_a_list_the_planner_asks_for(names):
    draft = PlanDraft(lookups=["screen"], scope="sector", sector="energy", side="sell", count=3,
                      parts=["Momentum", "made up"])  # fmt: skip
    plan = resolve(draft, "Weakest names in energy", names)
    assert (plan.kind, plan.sector, plan.count) == ("advice", "Energy", 3)
    assert plan.parts == ["momentum"] and "screen" not in plan.lookups


def test_a_company_nobody_knows_gets_no_list_of_others(names):
    plan = resolve(PlanDraft(kind="advice", companies=["Contoso"]), "Should I buy Contoso?", names)
    assert plan.kind == "data" and plan.unknown == ["Contoso"] and plan.lookups == []


@pytest.mark.parametrize(
    "question, named",
    [
        ("Should I buy bitcoin?", ["bitcoin"]),
        ("Should I buy some Contoso shares now?", ["Contoso"]),
        ("should i sell my Contoso stock before earnings", ["Contoso"]),
        ("Is it smart to invest in gold today?", ["gold"]),
        ("Should I buy Contoso or Fabrikam?", ["Contoso", "Fabrikam"]),
        ("How much should I put into Contoso?", ["Contoso"]),
        ("What should I buy?", []),
        ("Should I buy it?", []),
        ("Should I buy more?", []),
        ("Should I buy stocks now?", []),
        ("Should I buy growth stocks?", []),
        ("What are the best stocks to buy today?", []),
        ("What should I buy for my retirement?", []),
        ("What should I sell on my watchlist?", []),
        ("Which is the better buy?", []),
        ("Should I buy the dip?", []),
        ("Should I buy low and sell high?", []),
        ("Should I buy or sell?", []),
        ("Should I sell everything?", []),
        ("Should I buy Nvidia or wait?", ["Nvidia"]),
        ("Which should I sell first?", []),
        ("Should I buy dividend payers?", []),
    ],
)
def test_the_thing_someone_asks_about_buying(question, named):
    assert traded(question) == named


def test_something_not_covered_is_never_answered_with_other_companies(names):
    for draft in (PlanDraft(kind="advice"), PlanDraft(lookups=["screen"], scope="index")):
        plan = resolve(draft, "Should I buy bitcoin?", names)
        assert (plan.kind, plan.unknown, plan.lookups) == ("data", ["bitcoin"], [])
    both = resolve(PlanDraft(kind="advice"), "Should I buy Contoso or Apple?", names)
    assert (both.kind, both.ciks, both.unknown) == ("advice", [AAPL], ["Contoso"])
    # Once each, however it was written.
    twice = resolve(PlanDraft(companies=["contoso"]), "Should I buy Contoso?", names)
    assert len(twice.unknown) == 1


def test_a_sector_or_a_list_is_not_an_unknown_company(names):
    draft = PlanDraft(kind="advice")
    assert resolve(draft, "Should I buy tech?", names).scope == "sector"
    assert resolve(draft, "Should I invest in oil?", names).unknown == []


@pytest.mark.parametrize(
    "question, scope, sector, side, parts",
    [
        ("Which stocks are cheap and have low debt?", "index", None, "Buy",
         ["valuation", "balance sheet"]),
        ("worst stocks to own in energy", "sector", "Energy", "Sell", []),
        ("Which companies on my watchlist are cheap?", "watchlist", None, "Buy", ["valuation"]),
    ],
)  # fmt: skip
def test_without_the_planner_a_list_is_still_a_list(names, question, scope, sector, side, parts):
    plan = fallback(question, names)
    assert (plan.kind, plan.scope, plan.sector) == ("advice", scope, sector)
    assert (plan.side, plan.parts) == (side, parts)


def test_without_the_planner_other_questions_go_where_they_can_be_answered(names):
    assert fallback("What is a P/E ratio?", names).kind == "general"
    assert fallback("What is Apple's P/E ratio?", names).kind == "data"
    moved = fallback("Which stocks on my watchlist moved most since their report?", names)
    assert (moved.kind, moved.scope, moved.lookups) == ("data", "watchlist", ["watchlist"])
    named = fallback("Which companies mention tariffs?", names)
    assert (named.kind, named.lookups) == ("data", ["search_filings"])


@pytest.mark.parametrize(
    "question, lookups, wanted",
    [
        ("Compare the net debt to EBITDA of Apple and Nvidia", ["metrics"], ["net_debt_to_ebitda"]),
        ("How much debt does Apple have?", ["metrics"], ["net_debt_to_ebitda"]),
        ("Apple's operating margin and ROIC", ["metrics"],
         ["return_on_invested_capital", "operating_margin"]),
        ("What is Apple's free cash flow yield?", ["metrics"], ["free_cash_flow_yield"]),
        ("How have sales grown at Apple?", ["history"], ["revenue"]),
        ("Apple revenue and net income", ["history"], ["revenue", "net_income"]),
        ("What was Apple's EPS last quarter?", ["history"], ["diluted_eps"]),
        ("How has Apple's share price moved?", ["prices"], []),
        ("What is Apple's P/E ratio?", ["overview"], []),
    ],
)  # fmt: skip
def test_without_the_planner_the_figure_asked_for_is_looked_up(names, question, lookups, wanted):
    plan = fallback(question, names)
    assert (plan.kind, plan.lookups) == ("data", lookups)
    assert plan.measures + plan.items == wanted


@pytest.mark.parametrize(
    "question, by",
    [("Apple's EPS last year", "year"), ("Apple's yearly sales", "year"), ("Apple sales over the years", "year"),
     ("Apple's sales last quarter", "quarter"), ("How have Apple's sales grown?", "quarter")],
)  # fmt: skip
def test_without_the_planner_a_year_asked_for_is_a_year(names, question, by):
    assert fallback(question, names).by == by


def test_without_the_planner_a_figure_and_something_else_get_both(names):
    plan = fallback("How will tariffs hurt Apple's margins?", names)
    assert plan.lookups == ["metrics", "overview", "report_section", "search_filings"]
    assert "tariffs" in plan.terms
    # Words about debt in the filings, not a figure of any one company.
    assert fallback("Which companies mention debt?", names).lookups == ["search_filings"]


def test_without_the_planner_a_figure_can_be_ranked_or_be_about_the_company_before(names):
    most = fallback("Which companies have the most debt?", names)
    assert (most.lookups, most.measures, most.scope, most.highest) == (
        ["rank"], ["net_debt_to_ebitda"], "index", True)  # fmt: skip
    least = fallback("Which energy companies have the lowest margins?", names)
    assert (least.lookups, least.sector, least.highest) == (["rank"], "Energy", False)
    mine = fallback("Which companies on my watchlist have the most debt?", names)
    assert (mine.lookups[-1], mine.scope) == ("rank", "watchlist")
    before = fallback("And its debt?", names, in_play=[AAPL])
    assert (before.ciks, before.lookups) == ([AAPL], ["metrics"])
    assert fallback("What about debt?", names).lookups == ["search_filings"]


def test_the_worst_stocks_are_the_ones_to_sell():
    assert asked_side("worst stocks to own in energy") == "Sell"
    assert asked_side("Which stocks should I avoid?") == "Sell"
    assert asked_side("best stocks to own") == "Buy"


def test_a_misspelt_name_is_offered_not_assumed(names):
    plan = resolve(PlanDraft(kind="advice"), "Should I buy Biotechne?", names)
    assert plan.unknown == ["Biotechne"] and plan.ciks == []
    assert names.close("Biotechne") == "Bio-Techne" and names.close("Microsft") == "Microsoft"
    assert names.close("bitcoin") is None and names.close("Contoso") is None
    assert resolve(PlanDraft(kind="advice"), "best biotech stocks to buy", names).sector == (
        "Health Care")  # fmt: skip


# --- ordinary chat ----------------------------------------------------------------------------


def test_ordinary_chat_has_nothing_to_look_up(names):
    plan = resolve(PlanDraft(kind="chat"), "Write me a poem", names, in_play=[AAPL], shown=NVDA)
    assert (plan.kind, plan.ciks, plan.lookups) == ("chat", [], [])


def test_a_company_makes_it_a_question_for_the_data(names):
    plan = resolve(PlanDraft(kind="chat"), "Who runs Apple?", names)
    assert (plan.kind, plan.ciks) == ("data", [AAPL])
    # Typed without its capital, but the planner saw it.
    plan = resolve(PlanDraft(kind="chat", companies=["Apple"]), "who runs apple", names)
    assert (plan.kind, plan.ciks) == ("data", [AAPL])


def test_a_joke_about_a_company_is_a_joke(names):
    assert resolve(PlanDraft(kind="chat"), "Tell me a joke about Apple", names).kind == "chat"
    assert resolve(PlanDraft(kind="data"), "Tell me the story of Apple", names).kind == "data"


def test_buying_a_laptop_is_not_a_question_about_stocks(names):
    question = "Should I buy a laptop or a tablet?"
    assert resolve(PlanDraft(kind="chat"), question, names).kind == "chat"
    # What is traded stays with the rules, whatever the planner called it.
    for question in ("Should I buy bitcoin?", "Should I invest my savings?"):
        assert resolve(PlanDraft(kind="chat"), question, names).kind != "chat"


@pytest.mark.parametrize(
    "text",
    ["hi", "Hey there!", "whats up", "What's up?", "good morning", "how are you doing today?",
     "thanks", "ok thanks!", "Cool, thank you", "bye", "who are you?", "hey, what can you do?"],
)  # fmt: skip
def test_small_talk(text):
    assert small_talk(text)


@pytest.mark.parametrize(
    "text",
    ["whats up with Apple", "hi, how is Nvidia doing?", "good margins", "ok and its debt?",
     "what can you tell me about banks?", "what's up 10% today?", "why", "yes", ""],
)  # fmt: skip
def test_not_small_talk(text):
    assert not small_talk(text)


@pytest.mark.parametrize(
    "question, items, by",
    [
        ("How has Apple's debt changed over the last five years?", ["total_debt"], "year"),
        ("Apple's total debt each year", ["total_debt"], "year"),
        ("How much cash does Apple have?", ["cash", "cash_only"], "quarter"),
        ("Apple's debt and cash by year", ["total_debt", "cash", "cash_only"], "year"),
        ("Has Apple paid down its borrowings?", ["debt_repaid", "total_debt"], "year"),
    ],
)
def test_debt_and_cash_are_looked_up_as_filed(names, question, items, by):
    """Whether or not the planner's answer can be read."""
    alone = fallback(question, names)
    assert "history" in alone.lookups and alone.items == items and alone.by == by
    short = PlanDraft(kind="data", companies=["AAPL"], lookups=["metrics"], by=by,
                      measures=["net_debt_to_ebitda"])  # fmt: skip
    planned = resolve(short, question, names)
    assert planned.lookups == ["history", "metrics"] and planned.items == items
