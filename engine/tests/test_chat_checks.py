"""The checks on every line of an answer (chat/checks.py): no figure typed by the AI, no made-up
source, no wrong company and no advice reaches the reader."""

from __future__ import annotations

import json

import pytest

from tearsheet.chat.checks import LineChecks, LineReader
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Figure, Pack
from tearsheet.methodology import load
from tests.chat_data import AAPL, NVDA, seed


@pytest.fixture
def checks(database):
    seed(database.conn)
    pack = Pack()
    pack.add_figures(
        "Apple figures",
        [
            ("Year to September", [Figure("revenue", "amount", 478.8e9)]),
            ("Prices", [Figure("change over a year", "percent", 0.12)]),
            ("Since", [Figure("change since the report", "percent", -0.04)]),
        ],
        ciks=[AAPL],
    )
    pack.add_text(
        "passage",
        "Apple, 10-K, 30 Oct 2026, Risk factors",
        "The company expects memory costs to rise by 12% and may not be able to pass that on.",
        ciks=[AAPL],
    )
    pack.add_text("passage", "Nvidia, 10-Q", "Supply limits how much we can ship.", ciks=[NVDA])
    pack.add_block("table", "Apple’s figures", {}, [pack.items[0]])
    names = Names(database.conn)
    pack.names = {AAPL: names.name(AAPL), NVDA: names.name(NVDA)}
    return LineChecks(pack, names, load().names, 2026)


def fact(text, *sources):
    return {"t": "fact", "text": text, "sources": list(sources)}


def test_a_good_line_gets_its_figure_from_code(checks):
    line = checks.check(fact("Apple's revenue was {{fig:S1.1}} for the year.", "S1")).line
    assert line.text == "Apple's revenue was $478.8 billion for the year."
    assert line.sources == ["S1"]


def test_a_tag_cites_its_source_by_itself(checks):
    line = checks.check(fact("Apple expects memory costs to rise by {{fig:S2.1}}.")).line
    assert line.sources == ["S2"] and "12%" in line.text


@pytest.mark.parametrize(
    "text, sources, why",
    [
        ("Apple's revenue was $478.8 billion.", ["S1"], "number"),
        ("Apple's revenue was 478.8 billion dollars.", ["S1"], "number"),
        ("Apple's revenue more than doubled.", ["S1"], "number"),
        ("Memory costs could rise twelve percent at Apple.", ["S2"], "number"),
        ("Apple's revenue was {{fig:S1.9}}.", ["S1"], "placeholder"),
        ("Apple's revenue was {{fig:S7.1}}.", ["S1"], "placeholder"),
        ("Apple's revenue grew.", ["S9"], "wasn't given"),
        ("Apple's revenue grew.", [], "no source"),
        ("Apple's revenue grew.", "S1", "no source"),
        ("Nvidia expects memory costs to rise.", ["S2"], "isn't in the sources"),
        ("Apple rose {{fig:S1.3}} since the report.", ["S1"], "a rise that is a fall"),
        ("Apple fell {{fig:S1.2}} over the year.", ["S1"], "a fall that is a rise"),
        ("You should buy Apple while costs are low.", ["S2"], "advice"),
        ("Apple looks like a buy after the filing.", ["S2"], "advice"),
        ('Apple says costs "will certainly be passed on to customers".', ["S2"], "quotation"),
        ("Apple expects higher costs, see https://example.com.", ["S2"], "markup"),
        ("", ["S1"], "no words"),
        ("Apple expects higher costs. " * 40, ["S2"], "too long"),
    ],
)
def test_bad_facts_are_left_out(checks, text, sources, why):
    checked = checks.check({"t": "fact", "text": text, "sources": sources})
    assert checked.line is None
    assert why in " ".join(checked.reasons)


def test_a_fall_loses_its_minus_sign(checks):
    line = checks.check(fact("Apple fell {{fig:S1.3}} since the report.", "S1")).line
    assert line.text == "Apple fell 4.0% since the report."


def test_a_length_of_time_passes_only_when_the_source_or_question_says_it(checks):
    checks.pack.add_figures(
        "Apple: price",
        [("Change over 3 months", [Figure("change", "percent", 0.05)])],
        ciks=[AAPL],
    )
    rose = "Over the past {} months Apple rose {{{{fig:S4.2}}}}."
    tag = next(
        k for k, v in checks.pack.values.items() if k.startswith("fig:S4") and "%" in v.value
    )
    rose = rose.replace("fig:S4.2", tag)
    assert checks.check(fact(rose.format("three"), "S4")).line
    assert checks.check(fact(rose.format("six"), "S4")).line is None
    assert checks.check(fact("Apple's costs rose three times.", "S4")).line is None
    checks.question = "How did it do over six months?"
    # The question's own words may be used, but never for a change over another length of time.
    assert checks.check(fact(rose.format("six"), "S4")).line is None
    assert checks.check(fact("Apple says little about the next six months.", "S2")).line


def test_a_far_year_passes_only_when_the_source_says_it(checks):
    text = "Demand for Google's data centers drives growth through 2041, the company says."
    checks.pack.add_text("passage", "Apple, 10-K", text, ciks=[AAPL])
    assert checks.check(fact("Apple expects growth through 2041.", "S4")).line
    assert checks.check(fact("Apple expects growth through 2043.", "S4")).line is None
    assert checks.check(fact("Apple expects 2041 stores.", "S4")).line is None


def test_a_company_may_go_by_another_name_in_its_source(checks):
    checks.pack.add_text("passage", "Apple, 10-K", "Google pays Apple for search.", ciks=[AAPL])
    assert checks.check(fact("Google pays Apple for its place in search.", "S4")).line
    assert checks.check(fact("Google pays Apple for its place in search.", "S2")).line is None


def test_a_real_quotation_passes(checks):
    text = 'Apple says it "may not be able to pass that on".'
    assert checks.check(fact(text, "S2")).line.text == text


@pytest.mark.parametrize(
    "text",
    [
        "Apple has a high price for its earnings.",
        "A typical ratio is about 15.",
        "A typical ratio is {{fig:S1.1}}.",
        "Firms such as Contoso often have a high one.",
        "You should buy when it is low.",
    ],
)
def test_an_explanation_holds_no_figure_company_or_advice(checks, text):
    assert checks.check({"t": "general", "text": text}).line is None


def test_an_explanation(checks):
    text = "The price-to-earnings ratio sets a share's price against the profit behind it."
    assert checks.check({"t": "general", "text": text}).line.kind == "general"


def test_show_and_missing(checks):
    shown = checks.check({"t": "show", "id": "B1"}).line
    assert (shown.kind, shown.block, shown.sources) == ("show", "B1", ["S1"])
    assert checks.check({"t": "show", "id": "B1"}).line is None  # never twice
    assert checks.check({"t": "show", "id": "B4"}).line is None
    said = checks.check({"t": "missing", "about": "how many phones were sold"}).line
    assert said.text == "Not found in what was searched: how many phones were sold."
    assert checks.check({"t": "missing", "about": "the 40 million phones sold"}).line is None


@pytest.mark.parametrize("raw", [None, [], "text", {}, {"t": "heading", "text": "Risks"}, {"t": 4}])
def test_any_other_shape_is_refused(checks, raw):
    assert checks.check(raw).line is None


@pytest.mark.parametrize("size", [1, 3, 7, 1000])
def test_the_reader_finds_each_object_as_it_ends(size):
    objects = [{"t": "fact", "text": 'A "quoted" {brace} and \\ slash', "sources": ["S1"]},
               {"t": "missing", "about": "x"}]  # fmt: skip
    text = "```json\n" + "\n".join(json.dumps(o) for o in objects) + "\n```\ntrailing"
    seen = []
    reader = LineReader(seen.append)
    for start in range(0, len(text), size):
        reader.feed(text[start : start + size])
    assert seen == objects and not reader.unfinished


def test_the_reader_copes_with_an_array_and_a_broken_object():
    seen = []
    reader = LineReader(seen.append)
    reader.feed('[{"t":"general",\n "text":"a"}, {oops}, {"t":"show","id":"B1"}] {"t":"fa')
    assert seen == [{"t": "general", "text": "a"}, None, {"t": "show", "id": "B1"}]
    assert reader.unfinished


# --- the first review's finds ------------------------------------------------------------------

LONG = (
    "In 2024 revenue fell. The average contract is 1.3 years and the plan runs through 2041. We"
    " sold 254,098 systems and 2,030 kits. We use artificial intelligence, and a slowdown"
    " globally is likely. It is advisable. Diluted EPS was 4.25. Google pays us for search. We"
    " make the A19 chip and the iPhone 17. The second quarter was weak."
)


@pytest.fixture
def wide(checks):
    checks.pack.add_text("passage", "Apple, 10-K, Risk factors", LONG, ciks=[AAPL])
    checks.pack.add_figures(
        "Operating margin",
        [
            ("Apple Inc. (AAPL)", [Figure("operating margin", "percent", 0.33)]),
            ("Nvidia (NVDA)", [Figure("operating margin", "percent", 0.66)]),
        ],
        ciks=[AAPL, NVDA],
    )
    checks.margin = {v.value: k for k, v in checks.pack.values.items() if k.startswith("fig:S5.")}
    return checks


@pytest.mark.parametrize(
    "text",
    """Apple's revenue fell in 2023.
Apple's revenue fell to 2024.
Apple sold to 2030 stores.
Apple plans for 2041 stores.
Apple grew from 1995 to 2030 stores.
Apple cut jobs by 2,000.
Apple was profitable for 2030 days.
Apple's contracts run three years.
Apple closed for nine months.
Apple grew in Q3.
Apple grew in Q2 2021.
Apple grew in the third quarter.
Apple's revenue rose tenfold.
Apple's revenue rose threefold.
Apple's revenue halved.
Apple gets a tenth of sales from China.
Apple's sales rose by a fifth.
Apple gets two-fifths of sales from China.
Apple's profit fell by one percent.
Apple has one billion users.
Apple's sales fell ½.
Apple's sales fell ５ percent.
Apple's sales quadruple.
Apple says EPS was 4.2 for the year.
Apple sold "254" systems.
Apple grew "4.2" percent.
Apple makes the iPhone 18.
Apple reported in October.""".splitlines(),
)
def test_no_number_gets_through_in_other_clothes(wide, text):
    assert wide.check(fact(text, "S4")).line is None


@pytest.mark.parametrize(
    "text",
    """Apple's revenue fell in 2024.
Apple's plan runs through 2041.
Apple's second quarter was weak.
Apple makes the A19 chip and the iPhone 17.
Apple uses artificial intelligence and says Google pays it for search.
Apple says "a slowdown globally is likely".
Investors were told a slowdown is likely, Apple says.""".splitlines(),
)
def test_what_the_source_says_still_passes(wide, text):
    checked = wide.check(fact(text, "S4"))
    assert checked.line, checked.reasons


@pytest.mark.parametrize(
    "text",
    """Apple's revenue was minus {{fig:S1.1}}.
Apple's revenue was -{{fig:S1.2}}.
Apple's revenue was ${{fig:S1.1}}.
Apple's revenue was {{fig:S1.1}} billion.
Apple's revenue was {{fig:S1.1}}{{fig:S1.2}}.
Apple rose about {{fig:S1.3}} since the report.
Apple is higher by {{fig:S1.3}} since the report.
Apple rose to {{fig:S1.3}} since the report.
Apple fell about {{fig:S1.2}} over the year.
Apple is {{fig:S1.2}} lower over the year.""".splitlines(),
)
def test_a_tag_is_the_whole_figure_and_its_direction(checks, text):
    assert checks.check(fact(text, "S1")).line is None


def test_each_figure_stays_with_its_company(wide):
    apple, nvidia = wide.margin["33.0%"], wide.margin["66.0%"]

    def said(text):
        return wide.check(
            fact(text.replace("A!", f"{{{{{apple}}}}}").replace("N!", f"{{{{{nvidia}}}}}"))
        )

    for good in (
        "Apple's operating margin is A! and Nvidia's is N!.",
        "Operating margin is A! at Apple and N! at Nvidia.",
        "At N!, Nvidia's operating margin is above Apple's A!.",
        "Nvidia has the higher margin (N!), ahead of Apple (A!).",
    ):
        assert said(good).line, (good, said(good).reasons)
    for bad in (
        "Nvidia's operating margin is A! and Apple's is N!.",
        "Operating margin is N! at Apple and A! at Nvidia.",
        "Nvidia's operating margin is A!.",
        "Operating margins are A! and N!.",
    ):
        assert said(bad).line is None, bad


@pytest.mark.parametrize(
    "name", ["Intel", "Visa", "Dow", "Ball", "Meta", "Ford", "nvidia", "Samsung", "OpenAI", "BYD"]
)
def test_a_company_its_source_never_names_is_left_out(wide, name):
    assert wide.check(fact(f"{name}'s sales are growing.", "S4")).line is None


@pytest.mark.parametrize(
    "text",
    """Apple is a good buy.
Apple is a great investment at this price.
Now is the moment to load up on Apple.
Investors would do well to purchase Apple shares.
Apple's shares will reach a new high.
Apple's shares are cheap and set to rise.
Apple's shares are undervalued.
Apple is rated Buy.
Apple is worth a look.""".splitlines(),
)
def test_the_writer_gives_no_advice(wide, text):
    assert wide.check(fact(text, "S4")).line is None


@pytest.mark.parametrize(
    "text",
    """Samsung is a typical example.
Contoso often has a high one.
A high ratio, as at Nvidia, means hope.
A high ratio (Samsung) means hope.
A high ratio at BYD means hope.
A maker like "Contoso" has a high one.
A maker like eBay has a high one.
Meta has a high ratio and is losing users.
Target has a high ratio.
The company has a high ratio.
The iPhone maker has a high ratio.
In 2024 rates rose.
Rates were high in Q3.
A normal margin is about a tenth.
The usual ratio is one in ten.""".splitlines(),
)
def test_an_explanation_names_nobody_and_no_date(checks, text):
    assert checks.check({"t": "general", "text": text}).line is None


@pytest.mark.parametrize(
    "text",
    """Free cash flow is the cash left after a business pays for its equipment.
A high ratio can mean people expect profits to grow, while a low one can mean the shares are cheap.
Revenue is what customers pay; profit is what is left after costs.
A P/E ratio sets the price of a share against its yearly earnings.
Operating margin shows how much of each dollar of sales is left after running costs.
Banks earn interest, so gross margin means little for them.
The SEC is the regulator companies file their reports with.""".splitlines(),
)
def test_plain_explanations_pass(checks, text):
    checked = checks.check({"t": "general", "text": text})
    assert checked.line, checked.reasons


@pytest.mark.parametrize(
    "about",
    [
        "why Nvidia's profit collapsed",
        "Samsung's fraud",
        "sales; Apple is bankrupt",
        "Apple is shrinking",
    ],
)
def test_what_is_missing_claims_nothing(checks, about):
    assert checks.check({"t": "missing", "about": about}).line is None


# --- the second review's finds -----------------------------------------------------------------

FILED = (
    "Services revenue grew because of advertising and the App Store. Greater China sales declined"
    " because of weaker iPhone demand. We depend on suppliers in China mainland, India and"
    " Vietnam. Gross margin rose to 47.1% in 2026 from 46.2% in 2025 on a better mix. The"
    " European Commission fined us under the Digital Markets Act. In July 2025 we repaid"
    " €650 million of notes."
)


@pytest.fixture
def filed(checks):
    checks.pack.add_text("passage", "Apple Inc. (AAPL): 10-K, Item 7", FILED, ciks=[AAPL])
    checks.pack.add_figures(
        "Apple Inc. (AAPL): revenue by year, as filed",
        [
            ("Year ended 27 Sep 2025", [Figure("Revenue", "amount", 416.2e9)]),
            ("Year ended 26 Sep 2026", [Figure("Revenue", "amount", 478.8e9)]),
        ],
        ciks=[AAPL],
    )
    checks.pack.add_figures(
        "Apple Inc. (AAPL): price",
        [
            ("Over the past three months", [Figure("change", "percent", -0.12)]),
            ("Over the past year", [Figure("change", "percent", 0.31)]),
        ],
        ciks=[AAPL],
    )
    checks.pack.add_figures(
        "Nvidia (NVDA): price",
        [("Over the past year", [Figure("change", "percent", 0.4)])],
        ciks=[NVDA],
    )
    return checks


def tagged(checks, text):
    """[S5 47.1%] in a sentence, as that source's own tag."""
    import re

    def tag(match):
        source, value = match.group(1), match.group(2)
        return next(
            f"{{{{{k}}}}}"
            for k, v in checks.pack.values.items()
            if k.startswith(f"fig:{source}.") and v.value == value
        )

    return re.sub(r"\[(S\d) ([^\]]+)\]", tag, text)


@pytest.mark.parametrize(
    "text",
    """Services revenue grew at Apple, helped by advertising and the App Store.
Suppliers for Apple are spread over China, India and Vietnam.
Pressure has grown on Apple in China.
Performance was weak at Apple in Greater China.
Gross margin at Apple rose to [S4 47.1%] in 2026 from [S4 46.2%] in 2025.
Apple's gross margin was [S4 47.1%] in 2026, up from [S4 46.2%] the year before.
In July 2025 Apple repaid [S4 €650 million] of notes.
The European Commission fined Apple under the Digital Markets Act.
Apple's revenue was [S5 $416.2 billion] in the year ended [S5 27 Sep 2025] and [S5 $478.8 billion] in fiscal 2026.
Apple's revenue rose from [S5 $416.2 billion] in 2025 to [S5 $478.8 billion] in 2026.
Apple's shares rose [S6 31.0%] over the past year but fell [S6 12.0%] over the past three months.
Over the past year Nvidia rose [S7 40.0%], more than the [S6 31.0%] rise at Apple.
Apple and Nvidia rose [S6 31.0%] and [S7 40.0%], respectively.
Unlike Nvidia, which rose [S7 40.0%], Apple rose [S6 31.0%].""".splitlines(),
)
def test_natural_sentences_pass(filed, text):
    text = text.replace("[S6 12.0%]", "[S6 -12.0%]")
    checked = filed.check(fact(tagged(filed, text), "S4"))
    assert checked.line, checked.reasons


@pytest.mark.parametrize(
    "text",
    """Gross margin at Apple rose to [S4 47.1%] in 2025.
Apple's gross margin was [S4 46.2%] in 2026.
Apple's revenue was [S5 $478.8 billion] in fiscal 2025.
In 2025 Apple's revenue was [S5 $478.8 billion].
Apple's revenue in the year ended [S5 27 Sep 2025] was [S5 $478.8 billion].
Apple's revenue rose from [S5 $478.8 billion] in 2025 to [S5 $416.2 billion] in 2026.
Apple's shares rose [S6 31.0%] over the past three months.
Apple beat Nvidia, rising [S7 40.0%].
Apple and Nvidia rose [S7 40.0%] and [S6 31.0%], respectively.
Samsung's revenue was [S5 $478.8 billion].
Apple's shares had a gain of [S6 -12.0%].
Apple's shares had a decline of [S6 31.0%] over the year.
Apple's shares grew a strong [S6 -12.0%].
Apple's sales have risen for a decade.
Apple's sales rose for several years.
Apple's sales rose twentyfold.
Apple's growth is in the high teens.
Huawei leads the phone market in China.
Foxconn builds the phones, so tariffs raise its costs.
Samsung cut its prices in China.
Epic sued Apple over the App Store.
Alibaba's sales declined.
Regulators in France fined Apple.
Don't buy Apple.
Consider buying Apple.
Steer clear of Apple.
Apple's shares look expensive.
Apple is fairly valued.
Apple's shares should rise.
{{fig:}} Apple""".splitlines(),
)
def test_a_wrong_period_company_or_verdict_is_left_out(filed, text):
    assert filed.check(fact(tagged(filed, text), "S4")).line is None


def test_a_line_naming_nobody_goes_with_the_line_before(filed):
    assert filed.check(fact("Apple gives tariffs little space.", "S4")).line
    assert filed.check(fact(tagged(filed, "Its shares rose [S7 40.0%]."), "S7")).line is None
    assert filed.check(fact(tagged(filed, "Its shares rose [S6 31.0%]."), "S6")).line


@pytest.mark.parametrize(
    "text",
    """Backlog is the work a company has been hired to do but hasn't done yet.
Inventory is what a business has made or bought but not sold.
Goodwill is what a buyer pays above the value of the assets it gets.
Dilution happens when new shares make each old one a smaller piece.
Momentum compares today's price with the price a year ago.
Impairment is when an asset is worth less than the books say.
Take-or-pay means the buyer has to pay for the agreed amount even if it takes less.
Insider buying is when a company's own leaders buy its shares.
The stock price is what one share costs.
Item 1A of a yearly report lists the risks.""".splitlines(),
)
def test_definitions_pass(checks, text):
    checked = checks.check({"t": "general", "text": text})
    assert checked.line, checked.reasons


@pytest.mark.parametrize(
    "text",
    """Toyota runs on thin margins.
Volkswagen, for one, carries heavy debt.
Square charges a fee.
Gap runs on thin margins.
Rates have been high for years.
Tech shares fell last year.
So the shares are a bargain now.
A low ratio signals a buying opportunity.
Look for a low ratio before buying.""".splitlines(),
)
def test_an_explanation_is_not_about_now_or_anyone(checks, text):
    assert checks.check({"t": "general", "text": text}).line is None


def test_checking_a_line_takes_no_time_to_speak_of(checks):
    """It runs between the pieces of an answer, while Stop and everything else wait."""
    import time

    ciks = checks.names.ciks()[:60]
    item = checks.pack.add_figures(
        "Ranking",
        [
            (checks.names.name(c), [Figure("margin", "percent", 0.1), Figure("on", "percent", 0.2)])
            for c in ciks
        ],
        ciks=ciks,
    )
    last = [k for k in checks.pack.values if k.startswith(f"fig:{item.id}.")][-1]
    name = checks.names.name(ciks[-1])
    began = time.perf_counter()
    assert checks.check(fact(f"The margin at {name} is {{{{{last}}}}}.", item.id)).line
    checks.check(fact("Apple and Nvidia rose. " * 25, "S1"))
    assert checks.check(fact("Apple rose. " * 5000, "S1")).reasons == ["too long"]
    assert time.perf_counter() - began < 0.5


def test_half_an_emoji_is_dropped(checks):
    line = checks.check(fact("Apple expects higher costs \ud83d.", "S2")).line
    assert line.text.encode("utf-8")


# --- the third review's finds ------------------------------------------------------------------


@pytest.fixture
def periods(checks):
    """S4 quarters, S5 years, S6 prices, S7 Nvidia's prices, S8 two reports."""
    pack = checks.pack
    pack.add_figures(
        "Apple Inc. (AAPL): net income by quarter, as filed",
        [
            ("Quarter ended 27 Sep 2025", [Figure("Net income", "amount", 102.5e9)]),
            (
                "Quarter ended 26 Sep 2026 (worked out: the year less its first nine months)",
                [
                    Figure("Net income", "amount", 114.5e9),
                    Figure("against a year before", "percent", 0.117),
                ],
            ),
        ],
        ciks=[AAPL],
    )
    pack.add_figures(
        "Apple Inc. (AAPL): net income by year, as filed",
        [
            ("Year ended 27 Sep 2025", [Figure("Net income", "amount", -11.8e9)]),
            ("Year ended 26 Sep 2026", [Figure("Net income", "amount", 2.2e9)]),
        ],
        ciks=[AAPL],
    )
    pack.add_figures(
        "Apple Inc. (AAPL): price",
        [
            ("Over the past month", [Figure("change", "percent", -0.041)]),
            ("Over the past three months", [Figure("change", "percent", 0.016)]),
            ("Over the past year", [Figure("change", "percent", 0.257)]),
            (
                "This year so far, from the last close of 2025",
                [Figure("change", "percent", 0.264)],
            ),
        ],
        ciks=[AAPL],
    )
    pack.add_figures(
        "Nvidia (NVDA): price",
        [("Over the past year", [Figure("change", "percent", 0.177)])],
        ciks=[NVDA],
    )
    pack.add_figures(
        "Apple Inc. (AAPL): its reports",
        [
            ("Report of 5 Nov 2026", [Figure("estimated value", "price", 213.19)]),
            ("Report of 14 Dec 2026", [Figure("estimated value", "price", 246.11)]),
        ],
        ciks=[AAPL],
    )
    return checks


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Apple lost [S5 -$11.8 billion] in 2025.", "lost $11.8 billion"),
        ("Apple's net loss was [S5 -$11.8 billion] in 2025.", "loss was $11.8 billion"),
        ("Apple swung from a loss of [S5 -$11.8 billion] in 2025 to a profit of"
         " [S5 $2.2 billion] in 2026.", "loss of $11.8 billion in 2025 to a profit of $2.2"),
        ("Apple burned [S5 -$11.8 billion] in 2025.", "burned $11.8 billion"),
        ("Apple's net income was [S5 -$11.8 billion] in 2025.", "was -$11.8 billion"),
        ("Apple's net income fell to [S5 -$11.8 billion] in 2025.", "fell to -$11.8 billion"),
        ("Apple's shares dipped [S6 -4.1%] over the past month.", "dipped 4.1%"),
        ("Apple's shares are [S6 -4.1%] lower than a month ago.", "are 4.1% lower"),
        ("In the latest quarter, Apple's net income was [S4 $114.5 billion].", "$114.5 billion"),
        ("Apple's net income rose [S4 11.7%] from a year before to [S4 $114.5 billion].", "11.7%"),
        ("Apple's profit was higher than in the same quarter a year before.", "same quarter"),
        ("Over the past year Apple rose [S6 25.7%], and over the past three months [S6 1.6%].",
         "25.7%"),
        ("Apple's stock is up [S6 26.4%] in 2026.", "26.4%"),
        ("Apple's stock is up [S6 26.4%] so far this year.", "26.4%"),
        ("Apple beat Nvidia over the past year, up [S6 25.7%] versus [S7 17.7%].", "25.7%"),
        ("Apple rose more than Nvidia over the past year: [S6 25.7%] against [S7 17.7%].", "25.7%"),
        ("In the September quarter Apple's net income was [S4 $114.5 billion].", "$114.5 billion"),
        ("In the report of 14 Dec 2026 the estimated value for Apple was [S8 $246.11].", "$246.11"),
    ],
)  # fmt: skip
def test_the_ways_people_write_figures(periods, text, shown):
    text = text.replace("14 Dec 2026", "[S8 14 Dec 2026]")
    checked = periods.check(fact(tagged(periods, text), "S4", "S5", "S6"))
    assert checked.line, checked.reasons
    assert shown in checked.line.text


@pytest.mark.parametrize(
    "text",
    """Apple's net income was [S4 $114.5 billion] in fiscal 2026.
Apple's net income for the year ended [S4 26 Sep 2026] was [S4 $114.5 billion].
In the latest quarter Apple's net income was [S5 $2.2 billion].
Apple's yearly net income is [S4 $114.5 billion].
In the December quarter Apple's net income was [S4 $102.5 billion].
Apple's net loss was [S5 $2.2 billion] in 2026.
Apple's stock rose [S6 26.4%] in 2025.
Apple's stock is up [S6 1.6%] this year.
Apple's stock has gained [S6 25.7%] since the report.
Over the past year Apple rose [S6 1.6%], and over the past three months [S6 25.7%].
Apple beat Nvidia over the past year, up [S7 17.7%] versus [S6 25.7%].
In the report of [S8 5 Nov 2026] the estimated value for Apple was [S8 $246.11].
A quarter of Apple's profit is from services.""".splitlines(),
)
def test_a_figure_of_another_period_is_left_out(periods, text):
    assert periods.check(fact(tagged(periods, text), "S4", "S5", "S6")).line is None


def test_every_fall_in_a_list_loses_its_minus():
    from tearsheet.chat.checks import _signs

    for text, shown in (
        ("Its income fell -4.9% in 2021, -59.7% in 2022 and -78.9% in 2023.",
         "Its income fell 4.9% in 2021, 59.7% in 2022 and 78.9% in 2023."),
        ("They fell -4.9% and -7.4% over the past year.", "They fell 4.9% and 7.4% over the past year."),
        ("It is down -25.3% over the past year and -12.3% over the past three months.",
         "It is down 25.3% over the past year and 12.3% over the past three months."),
        ("It fell -4.9%, to a margin of -2.0%.", "It fell 4.9%, to a margin of -2.0%."),
        ("It fell -4.9%, against -2.0% for peers.", "It fell 4.9%, against -2.0% for peers."),
        ("It rose 5.0% in 2021 and -3.0% in 2022.", "It rose 5.0% in 2021 and -3.0% in 2022."),
    ):  # fmt: skip
        assert _signs(text) == shown


@pytest.mark.parametrize(
    "text",
    """Apple's net income so far this year is [S4 $114.5 billion].
In the first nine months of 2026 Apple's net income was [S4 $114.5 billion].
Apple earned [S5 -$11.8 billion] in 2025.
Apple made a profit of [S5 -$11.8 billion] in 2025.
Apple rose [S6 26.4%] over the past year.
Apple is down [S6 -4.1%] over the past month and [S6 1.6%] over the past three months.
The estimated value for Apple was [S8 $246.11] in the report of [S8 5 Nov 2026].""".splitlines(),
)
def test_more_figures_of_another_period_are_left_out(periods, text):
    assert periods.check(fact(tagged(periods, text), "S4", "S5", "S6")).line is None


def test_a_rating_is_the_companys_own(checks):
    checks.pack.add_figures(
        "Your watchlist",
        ["Apple Inc. (AAPL): rated Hold", "Nvidia (NVDA): rated Buy"],
        ciks=[AAPL, NVDA],
    )
    assert checks.check(fact("Apple is rated Hold.", "S4")).line
    assert checks.check(fact("Apple is rated Buy.", "S4")).line is None
    assert checks.check(fact("Nvidia is rated Buy, and Apple is rated Hold.", "S4")).line


@pytest.mark.parametrize(
    ("text", "wrong"),
    [
        ("Its value rose from $310.88 to $306.46.", True),
        ("Its value rose from $306.46 to $310.88.", False),
        ("Its value fell from $306.46 to $310.88.", True),
        ("Revenue rose from $980 million in 2025 to $1.2 billion in 2026.", False),
        ("The margin fell from 5.0% to -2.0%.", False),
        ("The margin fell from -2.0% to 5.0%.", True),
        ("Its net loss grew from $5.0 billion to $4.0 billion.", False),
    ],
)
def test_from_one_figure_to_another_goes_the_way_it_says(text, wrong):
    from tearsheet.chat.checks import _wrong_way

    assert _wrong_way(text) is wrong


@pytest.mark.parametrize(
    "text",
    """Apple is up [S6 26.4%] this year, measured from the last close of 2025.
Apple's stock has risen [S6 26.4%] since the last close of 2025.
From the last close of 2025, Apple's stock is up [S6 26.4%].
Apple's stock has risen [S6 26.4%] since the end of 2025.
Apple's stock is up [S6 26.4%] this year.
Apple rose [S6 25.7%] over the past year and [S6 26.4%] from the last close of 2025.
Apple's stock did better than Nvidia's, and the two companies both rose over the past year.
Of the two, Apple rose more over the past year: [S6 25.7%], against [S7 17.7%] for Nvidia.""".splitlines(),
)
def test_this_year_so_far_may_say_where_it_starts(periods, text):
    line = periods.check(fact(tagged(periods, text), "S6", "S7"))
    assert line.line is not None, line.reasons


@pytest.mark.parametrize(
    "text",
    """Apple's stock rose [S6 26.4%] in 2025.
Apple's stock is up [S6 26.4%] since the last close of 2024.
Apple's stock is up [S6 25.7%] since the last close of 2025.
The three companies rose over the past year.
Apple's stock rose in the two quarters.
Apple's margin has doubled in the two years.""".splitlines(),
)
def test_where_it_starts_is_not_the_year_it_is_of(periods, text):
    assert periods.check(fact(tagged(periods, text), "S6", "S7")).line is None


def test_the_past_years_high_and_low_may_say_which_day_the_year_ends(checks):
    checks.pack.add_figures(
        "Apple Inc. (AAPL): price",
        [
            ("Last close, 28 Dec 2026", [Figure("price", "price", 343.76)]),
            ("Lowest close in the past year, 30 Mar 2026", [Figure("price", "price", 246.63)]),
            ("Highest close in the past year, 27 Nov 2026", [Figure("price", "price", 358.54)]),
        ],
        ciks=[AAPL],
    )
    for text, good in (
        ("In the year to [S4 28 Dec 2026], Apple closed between [S4 $246.63] and [S4 $358.54].", True),
        ("In the year ended [S4 28 Dec 2026], Apple's lowest close was [S4 $246.63].", True),
        ("Apple closed on [S4 28 Dec 2026] at [S4 $343.76], near its high of [S4 $358.54].", True),
        ("In the year ended [S4 27 Nov 2026], Apple's lowest close was [S4 $246.63].", False),
        ("Apple closed on [S4 28 Dec 2026] at [S4 $358.54].", False),
        ("Apple closed on [S4 30 Mar 2026] at [S4 $343.76].", False),
    ):  # fmt: skip
        result = checks.check(fact(tagged(checks, text), "S4"))
        assert (result.line is not None) is good, (text, result.reasons)


# --- the shapes an answer is made of -----------------------------------------------------------------


def test_bold_marks_are_taken_off(checks):
    assert checks.check(fact("**Apple** expects higher costs.", "S2")).line.text == (
        "Apple expects higher costs."
    )


def test_every_sentence_of_a_paragraph_is_checked(checks):
    good = "Apple expects higher memory costs. Its revenue was {{fig:S1.1}} for the year."
    line = checks.check({"t": "text", "text": good, "sources": ["S1", "S2"]}).line
    assert line.kind == "fact" and line.text.endswith("$478.8 billion for the year.")
    bad = "Apple expects higher memory costs. Its revenue was $478.8 billion."
    assert checks.check({"t": "text", "text": bad, "sources": ["S1", "S2"]}).line is None


def test_a_point_and_its_label(checks):
    made = checks.check(
        {"t": "point", "label": "Memory costs", "text": "Apple expects them to rise.",
         "sources": ["S2"]}
    ).line  # fmt: skip
    assert (made.kind, made.style, made.label) == ("fact", "point", "Memory costs")
    for label in ("Up 40%", "Buy now", ""):
        assert (
            checks.check(
                {"t": "point", "label": label, "text": "Apple expects them to rise.",
                 "sources": ["S2"]}
            ).line
            is None
        ), label  # fmt: skip


def test_a_heading(checks):
    assert checks.check({"t": "head", "text": "What drove it"}).line.kind == "head"
    assert checks.check({"t": "head", "text": "Up 40% this year"}).line is None


def test_cheap_is_not_in_cheapness(checks):
    """A verdict word counts as the source's only when the source uses that very word."""
    checks.pack.add_text("report", "Apple report", "Its cheapness score is high.", ciks=[AAPL])
    assert checks.check(fact("Apple is cheap.", "S4")).line is None
