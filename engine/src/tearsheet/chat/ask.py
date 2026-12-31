"""One question from start to finish: what to look up, the looking up, the answer line by line,
and In depth the second check. Whatever has been shown is kept in `lines`, so a stop keeps it."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from tearsheet.ai.client import AIBudgetExhausted, AIClient, AISchemaError, Source
from tearsheet.ai.schemas import Strict
from tearsheet.chat import again, talk
from tearsheet.chat import plan as planning
from tearsheet.chat.checks import (
    _SENTENCE,
    NOT_FOUND,
    LineChecks,
    LineReader,
    Once,
    Told,
    figures_in,
)
from tearsheet.chat.download import MOST, Downloaded
from tearsheet.chat.gather import Gathered, House, gather, read_only, scope_of
from tearsheet.chat.house import SMALL_LINE, WHY
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Line, Pack
from tearsheet.chat.plan import Plan, PlanDraft
from tearsheet.chat.skills import Skill, plan_for
from tearsheet.chat.stocks import Stock
from tearsheet.chat.talk import small_talk
from tearsheet.prompts import load_prompt

log = logging.getLogger(__name__)

NOTHING_HERE = "Nothing saved here answers this."
NO_WORDS = "No explanation of this passed the checks. Asking it another way may help."
# An In depth answer whose second check couldn't run, said in the answer itself.
NOT_CHECKED = "The second check couldn’t run, so this answer was not checked a second time."
NEEDS_AI = "Explaining this needs the AI, and it couldn’t be reached this time."
PLAIN = "A written answer couldn’t be made this time, so here is what Tearsheet has saved."
WHY_IT = "Why"
LENGTH = {
    "fast": "Write the lead, then 3 to 7 more pieces.",
    "depth": "Write the lead, then 6 to 14 more pieces: what supports it, what weighs against it"
    " and what is unclear.",
}
# For a few companies, In depth or when the question is about what could go wrong.
FEW = 4
FULLER = (
    "For this answer, write three to five sentences for each company, up to ninety words in place"
    " of fifty. After what drives it, give two or three separate risks, the most serious first,"
    " each with what it could do to the business, as its sources say."
)
_RISKS = re.compile(
    r"\b(?:go(?:es|ing)? wrong|risk(?:s|y|ier|iest)?|downsides?|worr(?:y|ies|ied)|dangers?"
    r"|bear case|case against|lose money)\b",
    re.I,
)


class Finding(Strict):
    line: int
    mark: Literal["unsupported", "figure", "tone"]
    explanation: str


class ChatCheck(Strict):
    findings: list[Finding] = Field(default_factory=list)


class Events:
    """What the app is told while an answer is made. The server's version sends notes."""

    def step(self, name: str, text: str) -> None: ...

    def looked(self, pack: Pack) -> None: ...

    def line(self, n: int, line: Line) -> None: ...

    def struck(self, n: int, reason: str) -> None: ...

    def cleared(self) -> None: ...


Fetch = Callable[[Sequence[int], Callable[[int, int], None]], Awaitable[Downloaded]]


@dataclass
class Question:
    text: str
    mode: str = "fast"
    skill: Skill | None = None
    # The companies chosen for a skill, or the one whose page the question was asked from.
    ciks: list[int] = field(default_factory=list)
    shown: int | None = None
    # The questions before it in the chat: text, companies, the answer's words.
    earlier: list[tuple[str, list[int], str]] = field(default_factory=list)


class Ask:
    def __init__(
        self,
        question: Question,
        *,
        db_path: Path,
        raw_dir: Path,
        lists: dict[str, Any],
        ai: Callable[[], AIClient],
        checker: Callable[[AIClient], AIClient | None] = lambda ai: None,
        fetch: Fetch | None = None,
        now: datetime,
        events: Events | None = None,
        index_path: Path | None = None,
    ):
        self.question, self.fetch = question, fetch
        # Made when first needed.
        self._make_ai, self._make_checker = ai, checker
        self.clients: list[AIClient] = []
        self._checker: AIClient | None = None  # who does the second check
        self.db_path, self.raw_dir, self.index_path = db_path, raw_dir, index_path
        self.lists, self.now, self.events = lists, now, events or Events()
        # Line n is lines[n - 1] while the answer is made; a "gap" keeps the place of one that is
        # being written or put right.
        self.lines: list[Line] = []
        self.pack = Pack()
        self.plan = Plan()
        self.found: Gathered | None = None
        self.left_out: list[str] = []
        self.notes: list[str] = []
        # none: Fast, or an answer code wrote. pending, done, failed: the second check's.
        self.check = "none"
        # Why the AI couldn't do its part. The answer is finished without it and this said.
        self.trouble: Exception | None = None
        self._checks: LineChecks | None = None
        self._told = Told()
        self._settled = False
        self._slots: dict[int, int] = {}  # the line that waits for each company's reasons

    # --- the whole of it ----------------------------------------------------------------------

    async def run(self) -> None:
        self.events.step("understand", "Working out what to look up")
        self.plan = await self._plan()
        if self.question.mode == "depth" and self.plan.kind == "data":
            await self._download()
        # Ordinary chat has nothing to look up.
        found = await self._look() if self.plan.kind != "chat" else Gathered(self.pack)
        nothing = self.plan.kind == "data" and not self.pack.items
        if self.trouble is None and not nothing and (found.house is None or self._slots):
            try:
                await self._write()
                if self.plan.kind in ("data", "advice"):
                    await self._look_again()
                if self.question.mode == "depth" and self.plan.kind not in ("general", "chat"):
                    await self._second_check()
            except asyncio.CancelledError:
                raise
            except AIBudgetExhausted:
                log.warning("the calls for an answer ran out before it was done")
            except Exception as exc:  # noqa: BLE001 - said once the answer is whole
                self.trouble = exc
        self.settle()
        if self.trouble is not None:
            raise self.trouble

    async def without_ai(self) -> None:
        """Finish by code alone, for when the time is up."""
        if self.found is None and self.plan.kind != "chat":
            q = self.question
            if self.plan == Plan():
                names = await asyncio.to_thread(self._names)
                in_play = q.earlier[-1][1] if q.earlier else []
                self.plan = planning.fallback(q.text, names, in_play=in_play, shown=q.shown)
            await self._look()
        self.settle()

    async def _look(self) -> Gathered:
        self.events.step("look", "Looking it up")
        found = await asyncio.to_thread(
            gather,
            self.db_path,
            self.raw_dir,
            self.plan,
            self.question.text,
            now=self.now,
            mode=self.question.mode,
            index_path=self.index_path,
            asked=[a for a, _, _ in self.question.earlier],
        )
        self.found, self.pack = found, found.pack
        self.events.looked(found.pack)
        if found.house is not None:
            self._set_out(found.house)
        return found

    @property
    def ai(self) -> AIClient:
        if not self.clients:
            self.clients.append(self._make_ai())
        return self.clients[0]

    def _add(self, line: Line) -> int:
        self.lines.append(line)
        self.events.line(len(self.lines), line)
        return len(self.lines)

    def _put(self, n: int, line: Line) -> None:
        self.lines[n - 1] = line
        self.events.line(n, line)

    def _set_out(self, frame: House) -> None:
        """Everything code wrote, shown at once, with a place for each company's reasons."""
        for line in frame.before:
            self._add(line)
        if frame.stocks:
            self._add(Line("head", WHY if len(frame.stocks) > 1 else WHY_IT))
        for stock in frame.stocks:
            label = frame.why[stock.cik].label
            self._slots[stock.cik] = self._add(Line("gap", "", style="point", label=label))
        for line in frame.after:
            self._add(line)

    def _facts(self) -> list[tuple[int, Line]]:
        """What the AI said that rests on sources."""
        return [
            (n, x)
            for n, x in enumerate(self.lines, 1)
            if x.ai and x.kind == "fact" and not x.struck
        ]

    # --- the end, however it came ---------------------------------------------------------------

    def settle(self) -> None:
        """Make the answer whole: code's own words wherever the AI's are missing or didn't hold,
        so it is never empty and never stops half way. Also after the AI failed or time ran out."""
        found = self.found
        if self._settled or (found is None and self.plan.kind != "chat"):
            return
        self._settled = True
        sides: dict[int, Line] = {}
        if found is None:
            self.lines = [x for x in self.lines if x.kind == "say"] or [self._reply()]
            return
        if found.house is not None:
            for cik, n in self._slots.items():
                if self.lines[n - 1].kind == "gap" or self.lines[n - 1].struck:
                    self._put(n, found.house.why[cik])
                elif other := found.house.other_side(cik, self.lines[n - 1].text):
                    sides[id(self.lines[n - 1])] = other
        self.left_out += [x.struck for x in self.lines if x.struck]
        lines = _one_missing([x for x in self.lines if x.kind != "gap" and not x.struck])
        if found.house is None:
            lines = self._rounded_off(lines, found)
        elif found.house.stocks:
            lines.append(Line("note", SMALL_LINE, style="small"))
        lines = [y for x in lines for y in ((x, sides[id(x)]) if id(x) in sides else (x,))]
        # A heading with nothing under it.
        self.lines = [
            x
            for n, x in enumerate(lines)
            if x.kind != "head" or (n + 1 < len(lines) and lines[n + 1].kind != "head")
        ]
        if self.check != "none" and not self._facts():
            self.check = "none"
        if self.check in ("failed", "pending"):
            small = next((n for n, x in enumerate(self.lines) if x.style == "small"), None)
            self.lines.insert(
                len(self.lines) if small is None else small, Line("note", NOT_CHECKED)
            )

    def _reply(self) -> Line:
        """Code's own words when ordinary chat got none from the AI."""
        text = small_talk(self.question.text)
        return Line("say", text or (talk.NO_REPLY if self.trouble is None else talk.NEEDS_AI))

    def _rounded_off(self, lines: list[Line], found: Gathered) -> list[Line]:
        """An answer the AI wrote: the answer first, something to look at, and what is saved
        when nothing it wrote can be shown."""
        if self.plan.kind == "general":
            return lines or [Line("note", NO_WORDS if self.trouble is None else NEEDS_AI)]
        first = next((n for n, x in enumerate(lines) if x.kind == "fact"), None)
        if first is None:
            said = [x for x in lines if x.kind in ("missing", "general")]
            here = [Line("missing", m) for m in self.pack.missing]
            if found.plain:
                said += [] if said else here
                return [*said, Line("note", PLAIN), *found.plain, _small()]
            return said or here or [Line("missing", NOTHING_HERE)]
        if lines[first].style != "lead" and (words := self._asked_words(found)) is not None:
            # The AI's own first line didn't hold, and a later one isn't the answer, unless it
            # gives the very figures.
            facts = [n for n, x in enumerate(lines) if x.kind == "fact"]
            same = next(
                (n for n in facts if figures_in(words.text) & figures_in(lines[n].text)), None
            )
            lines.insert(0, words if same is None else lines.pop(same))
        else:
            lines.insert(0, lines.pop(first))
        lines[0].style, lines[0].label = "lead", None
        lines[0].text = lead_words(lines[0].text)
        if not any(x.kind == "show" for x in lines):
            charts = [b for b in self.pack.blocks if b.kind != "passage"]
            # What the question asked for, before the key figures every answer has at hand.
            charts.sort(key=lambda b: b.id not in found.asked)
            block = charts[0] if charts else None
            if block is not None:
                lines.insert(1, Line("show", block.title, list(block.source_ids), block.id))
        return [*lines, _small()]

    def _asked_words(self, found: Gathered) -> Line | None:
        """The figures the question asked for, in code's own sentence."""
        # The chart the AI put first shows what it took the question to be about.
        shown = [x.block for x in self.lines if x.kind == "show" and not x.struck]
        block = min(
            (
                b
                for b in self.pack.blocks
                if b.id in found.asked and b.kind != "passage" and b.words
            ),
            key=lambda b: shown.index(b.id) if b.id in shown else len(shown),
            default=None,
        )
        if block is None:
            return None
        return Line("fact", block.words, list(block.source_ids), style="lead")

    # --- 1. what to look up -------------------------------------------------------------------

    async def _plan(self) -> Plan:
        q = self.question
        names = await asyncio.to_thread(self._names)
        if q.skill is not None:
            return plan_for(q.skill, q.ciks, q.text, names)
        if small_talk(q.text) and not names.mentioned(q.text):
            return Plan(kind="chat")  # nothing to work out, so it is answered in one call
        in_play = q.earlier[-1][1] if q.earlier else []
        if planning.asks_for_advice(q.text) or planning.rating_asked_for(q.text, names):
            # Code writes the answer's frame, so no call is needed to know what to look up.
            named = planning.resolve(
                PlanDraft(kind="advice"), q.text, names, in_play=in_play, shown=q.shown
            )
            if named.kind == "advice" and (named.ciks or named.sure):
                return named
        prompt = load_prompt("chat_plan")
        try:
            draft = await self.ai.structured(
                task="chat_plan",
                instructions=planning.instructions(
                    q.text,
                    names,
                    [(asked, ciks) for asked, ciks, _ in q.earlier],
                    self.now.date(),
                    prompt.text,
                ),
                sources=[],
                schema=PlanDraft,
                prompt_version=prompt.version,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - what is saved is still shown, then this said
            if not isinstance(exc, AISchemaError | AIBudgetExhausted):
                self.trouble = exc
            return planning.fallback(q.text, names, in_play=in_play, shown=q.shown)
        plan = planning.resolve(draft, q.text, names, in_play=in_play, shown=q.shown)
        planning.add_balances(plan, q.text, now=True)
        return plan

    def _names(self) -> Names:
        conn = read_only(self.db_path)
        try:
            return Names(conn)
        finally:
            conn.close()

    # --- 2. today's filings (In depth) ----------------------------------------------------------

    def _covered(self) -> list[int] | None:
        conn = read_only(self.db_path)
        try:
            return scope_of(self.plan, Names(conn), conn)[0]
        finally:
            conn.close()

    async def _download(self) -> None:
        if self.fetch is None or "search_filings" not in self.plan.lookups:
            return
        ciks = await asyncio.to_thread(self._covered)
        if not ciks:
            if ciks is None:
                self.notes.append(
                    f"SEC wasn’t asked for new filings: that covers up to {MOST} companies at a"
                    " time. Name some, or a sector, to include today’s."
                )
            return
        if len(ciks) > MOST:
            self.notes.append(
                f"SEC wasn’t asked for new filings: {len(ciks)} companies are covered and it does"
                f" up to {MOST} at a time. Narrow the question to include today’s."
            )
            return

        def progress(done: int, of: int) -> None:
            self.events.step("download", f"Checking SEC for new filings: {done} of {of} companies")

        got = await self.fetch(ciks, progress)
        if got.new:
            self.notes.append(
                f"Downloaded {got.new} new filing{'s' if got.new != 1 else ''} from SEC."
            )
        elif got.checked:
            self.notes.append("SEC was asked for new filings today, and there were none.")
        if got.failed:
            names = await asyncio.to_thread(self._names)
            who = ", ".join(names.name(c) for c in got.failed)
            self.notes.append(f"SEC’s filings couldn’t be read today for {who}.")

    # --- 3. the answer ------------------------------------------------------------------------

    def _instructions(self, extra: str = "") -> str:
        q, pack = self.question, self.pack
        if self.plan.kind == "chat":
            parts = [load_prompt("chat_talk").text, f"Today is {self.now.date().isoformat()}."]
            if q.earlier:
                parts.append(
                    "Earlier in this chat:\n"
                    + "\n".join(f"They said: {a[:300]}\nYou said: {w}" for a, _, w in q.earlier)
                )
            parts.append(f"Their message:\n{q.text}")
            return "\n\n".join([*parts, extra] if extra else parts)
        parts = [load_prompt("chat_write").text]
        if self._slots:
            who = "\n".join(f"- {s.name}" for s in self._stocks())
            parts.append(f"{load_prompt('chat_why').text}\n\nThe companies:\n{who}")
            if done := [x.text.replace("**", "") for x in self.lines if x.kind == "fact"]:
                parts.append("The lines already written:\n" + "\n".join(f"- {t}" for t in done))
            if len(self._slots) <= FEW and (q.mode == "depth" or _RISKS.search(q.text)):
                parts.append(FULLER)
        elif self.plan.kind == "general":
            parts.append(
                "This question is about what something means, so answer it with 2 to 5 general"
                " lines and nothing else."
            )
        else:
            parts.append(LENGTH[q.mode])
        if q.skill is not None and q.skill.guide:
            parts.append(q.skill.guide)
        parts.append(f"Today is {self.now.date().isoformat()}.")
        if pack.searched:
            parts.append("What was looked through: " + " ".join(pack.searched))
        if pack.missing:
            parts.append("Not found here:\n" + "\n".join(f"- {m}" for m in pack.missing))
        if pack.blocks and not self._slots:
            parts.append(
                "What you can show:\n"
                + "\n".join(
                    f"- {b.id}: {_BLOCK_WORDS[b.kind]}, {b.title} (from {', '.join(b.source_ids)})"
                    for b in pack.blocks
                )
            )
        if q.earlier:
            parts.append(
                "Earlier in this chat, only so you know what the question refers to. Don't take"
                " facts from it:\n"
                + "\n".join(f"Asked: {a[:300]}\nAnswered: {w}" for a, _, w in q.earlier)
            )
        asked = q.text if q.skill is None else f"{q.skill.title}. {q.text}".strip()
        parts.append(f"The question:\n{asked}")
        if extra:
            parts.append(extra)
        return "\n\n".join(parts)

    def _sources(self, ids: set[str] | None = None) -> list[Source]:
        return [
            Source(i.id, f"{i.heading}\n{i.shown}")
            for i in self.pack.items
            if ids is None or i.id in ids
        ]

    def _stocks(self) -> list[Stock]:
        frame = self.found.house if self.found is not None else None
        return frame.stocks if frame is not None else []

    async def _write(self) -> None:
        """The writer's lines, each checked and shown as soon as it is whole. Those that fail
        keep their place and go back once, together, with what was wrong."""
        self.events.step("write", "Writing the answer")
        names = await asyncio.to_thread(self._names)
        self._checks = LineChecks(self.pack, names, self.lists, self.now.year, self.question.text)
        if self.question.mode == "depth" and self.plan.kind not in ("general", "chat"):
            self.check = "pending"
        self._told = Told(self.question.text)
        for line in self.lines:  # what code has written round the places kept
            self._told.add(line)
        failed: dict[int, tuple[Any, list[str]]] = {}
        once = Once()

        def on_object(raw: Any) -> None:
            if not self._slots and once.said(raw):
                log.info("a line of an answer had been told already")
                return
            line, reasons = self._read(raw)
            if line is None and _quietly(raw, reasons):
                return
            n = self._place(raw, line)
            if n is None:
                self.left_out.append("a point nobody asked for")
            elif line is not None:
                self._put(n, line) if n <= len(self.lines) else self._add(line)
            elif not isinstance(raw, dict) or raw.get("t") in ("show", "head"):
                log.info("a line of an answer was left out: %s", "; ".join(reasons))
            else:
                if n > len(self.lines):
                    self.lines.append(Line("gap", ""))
                failed[n] = (raw, reasons)

        await self._call(self._instructions(), self._sources(), on_object)
        for cik, n in self._slots.items():  # a company it passed over
            if self.lines[n - 1].kind == "gap" and n not in failed:
                name = next(s.name for s in self._stocks() if s.cik == cik)
                failed[n] = ({"t": "point", "label": name}, ["not written"])
        if failed:
            await self._put_right(failed)

    def _read(self, raw: Any, *, last: bool = False) -> tuple[Line | None, list[str]]:
        """One object the writer sent, checked. `last`: it has been sent back once already."""
        assert self._checks is not None
        if self.plan.kind == "general" and isinstance(raw, dict) and raw.get("t") != "general":
            if raw.get("t") in ("show", "head"):
                return None, ["not an explanation"]
            # The meaning itself, sent as the answer's first line: an explanation all the same,
            # and held to an explanation's checks.
            raw = {"t": "general", "text": raw.get("text")}
        checked = self._checks.say(raw) if self.plan.kind == "chat" else self._checks.check(raw)
        line = checked.line
        if line is not None and (again := self._told.again(line, last=last)):
            return None, again
        if line is not None:
            self._told.add(line)
            line.ai = True
            if line.style == "lead":
                line.text = lead_words(line.text)
        return line, checked.reasons

    def _place(self, raw: Any, line: Line | None) -> int | None:
        """The number a new line gets: its company's, when code has kept a place for it."""
        if not self._slots:
            return len(self.lines) + 1
        assert self._checks is not None
        label = raw.get("label") if isinstance(raw, dict) else None
        cik = self._checks.names.find(label) if isinstance(label, str) else None
        n = self._slots.get(cik) if cik is not None else None
        if n is None or self.lines[n - 1].kind != "gap":
            return None
        if line is not None:
            line.label = self.lines[n - 1].label
        return n

    async def _call(
        self, instructions: str, sources: list[Source], on_object: Callable[[Any], None]
    ) -> None:
        reader = LineReader(on_object)
        task = "chat_talk" if self.plan.kind == "chat" else "chat_write"
        version = load_prompt(task).version
        if self._slots:
            version += f"+{load_prompt('chat_why').version}"
        try:
            await self.ai.lines(
                task=task,
                instructions=instructions,
                sources=sources,
                on_text=reader.feed,
                prompt_version=version,
                # A hello doesn't need the larger model, and comes back sooner without it.
                model=self.ai.model_for("chat_plan")
                if task == "chat_talk" and small_talk(self.question.text)
                else None,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            from tearsheet.ai.client import AIAuthError, AIToolUseAttempt

            # An answer from a call that broke the rules, or from another sign-in, isn't kept.
            if isinstance(exc, AIToolUseAttempt | AIAuthError):
                self._take_back()
            raise
        if reader.unfinished:
            self.left_out.append("cut off")

    def _take_back(self) -> None:
        """Without anything the AI wrote."""
        self.events.cleared()
        kept = []
        for x in self.lines:
            if not x.ai:
                kept.append(x)
            elif x.style == "point" and self._slots:
                kept.append(Line("gap", "", style="point", label=x.label))
        self.lines = kept
        for n, line in enumerate(kept, 1):
            self.events.line(n, line)

    async def _put_right(self, failed: dict[int, tuple[Any, list[str]]]) -> None:
        """One more try at the lines that failed, each in its own place."""
        import json

        log.info("lines sent back: %s", "; ".join(r[0] for _, r in failed.values()))
        rows = "\n".join(
            f"{json.dumps({'n': n, **raw} if isinstance(raw, dict) else {'n': n}, ensure_ascii=False)}"
            f"\nWrong: {'; '.join(why)}"
            for n, (raw, why) in failed.items()
        )
        done: set[int] = set()

        def on_object(raw: Any) -> None:
            n = raw.get("n") if isinstance(raw, dict) else None
            if n not in failed or n in done or raw.get("t") == "drop":
                return
            line, reasons = self._read(raw, last=True)
            if line is None or line.kind in ("show", "head"):
                self.left_out.append(reasons[0] if reasons else "not a sentence")
                return
            done.add(n)
            if self._slots:
                line.label = self.lines[n - 1].label or line.label
            self._put(n, line)

        await self._call(
            self._instructions(
                "You have answered this already, and these lines of yours failed their checks."
                " Write each one again so that it passes: one JSON object to a line, with the same"
                ' "n", in the same shape. Where the sources can\'t say it, write {"n": its number,'
                ' "t": "drop"}. Write nothing else.\n'
                f"{rows}"
            ),
            self._sources(),
            on_object,
        )
        self.left_out += [why[0] for n, (_, why) in failed.items() if n not in done]

    # --- the second look ------------------------------------------------------------------------

    async def _look_again(self) -> None:
        """Before the reader is told something isn't there: search for that very thing once more
        (again.py), and have the line written again from what turns up."""
        gaps = {n: x for n, x in enumerate(self.lines, 1) if again.says_not_there(x)}
        if not gaps:
            return
        from tearsheet.ai.client import AIAuthError, AIToolUseAttempt

        try:
            self.events.step("look", "Looking again for what wasn’t there")
            new = await asyncio.to_thread(
                again.look_again,
                self.db_path,
                self.raw_dir,
                self.pack,
                self.question.text,
                self.plan.ciks,
                list(gaps.values()),
                now=self.now,
                index_path=self.index_path,
            )
            if new:
                await self._write_again(gaps, {i.id for i in new})
        except (asyncio.CancelledError, AIToolUseAttempt, AIAuthError):
            raise
        except Exception as exc:  # noqa: BLE001 - the answer stands as it was written
            log.warning("the second look failed: %s", exc)

    async def _write_again(self, gaps: dict[int, Line], fresh: set[str]) -> None:
        import json

        rows = "\n".join(
            json.dumps(
                {"n": n, "t": x.style or "text", "label": x.label, "text": x.text},
                ensure_ascii=False,
            )
            for n, x in gaps.items()
        )
        # What a line said before doesn't count against what it says now.
        self._told = Told(self.question.text)
        for n, line in enumerate(self.lines, 1):
            if n not in gaps and line.kind != "gap":
                self._told.add(line)
        done: set[int] = set()

        def on_object(raw: Any) -> None:
            n = raw.get("n") if isinstance(raw, dict) else None
            if n not in gaps or n in done or raw.get("t") in ("keep", "drop"):
                return
            line, _ = self._read(raw, last=True)
            # Only a line that rests on something newly found takes the old one's place.
            if line is None or line.kind != "fact" or not fresh & set(line.sources):
                return
            done.add(n)
            old = self.lines[n - 1]
            if old.kind == "fact":
                line.style = old.style
            line.label = old.label or line.label
            self._put(n, line)

        await self._call(
            self._instructions(
                "You have answered this already, and these lines of yours say something isn't"
                " there. Code has looked again, and what it found is among the sources. Where they"
                ' answer a line, write it again with the same "n", in the same shape: say what'
                ' they give and cite them. Where they don\'t, write {"n": its number, "t":'
                ' "keep"}. Write nothing else.\n'
                f"{rows}"
            ),
            self._sources(fresh | {s for x in gaps.values() for s in x.sources}),
            on_object,
        )

    # --- 4. the second check (In depth) ---------------------------------------------------------

    async def _second_check(self) -> None:
        try:
            facts = self._facts()
            if not facts:
                return
            struck = await self._check(facts)
            if struck:
                before = {n: x.text for n, x in struck.items()}
                # What was struck out hasn't been said, so its place may use the same figures.
                self._told = Told(self.question.text)
                for line in self.lines:
                    if not line.struck:
                        self._told.add(line)
                await self._put_right(
                    {
                        n: (
                            {"t": x.style or "text", "label": x.label, "text": x.text},
                            [x.struck or ""],
                        )
                        for n, x in struck.items()
                    }
                )
                fresh = [(n, x) for n, x in self._facts() if before.get(n, x.text) != x.text]
                if fresh:
                    await self._check(fresh)
            self.check = "done"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the answer stays, marked as not checked
            log.warning("the second check of an answer failed: %s", exc)
            self.check = "failed"

    async def _check(self, facts: list[tuple[int, Line]]) -> dict[int, Line]:
        """Strike out what the second reader marks: the other AI tool, or the one that wrote the
        answer when there is no other or it can't."""
        if self._checker is None:
            other = self._make_checker(self.ai)
            if other is not None:
                self.clients.append(other)
            self._checker = other or self.ai
        self.events.step("check", "Checking against the filings")
        prompt = load_prompt("chat_check")
        numbered = "\n".join(
            f"{n}. {f'{x.label}: ' if x.label else ''}{x.text.replace('**', '')}"
            f" [{', '.join(x.sources)}]"
            for n, x in facts
        )
        cited = {s for _, x in facts for s in x.sources}

        async def read_by(client: AIClient) -> ChatCheck:
            return await client.structured(
                task="chat_check",
                instructions=f"{prompt.text}\n\nThe lines to check:\n{numbered}",
                sources=[
                    Source(i.id, f"{i.title}\n{i.text}") for i in self.pack.items if i.id in cited
                ],
                schema=ChatCheck,
                prompt_version=prompt.version,
            )

        try:
            found = await read_by(self._checker)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - signed out, a model it may not use, no answer
            if self._checker is self.ai:
                raise
            log.warning("the other tool couldn't do the second check: %s", exc)
            self._checker = self.ai
            found = await read_by(self._checker)
        by_number, struck = dict(facts), {}
        for finding in found.findings:
            line = by_number.pop(finding.line, None)
            if line is None:
                continue
            line.struck = " ".join(finding.explanation.split())[:300] or "It didn’t hold up."
            self.events.struck(finding.line, line.struck)
            struck[finding.line] = line
        return struck

    # --- the finished answer ------------------------------------------------------------------

    def out(self, error: str | None = None) -> dict[str, Any]:
        """protocol.AskAnswer: only the sources and charts its lines use."""
        lines = [x for x in self.lines if x.kind != "gap" and not x.struck]
        used = {s for x in lines for s in x.sources}
        shown = {x.block for x in lines if x.block}
        blocks = [b for b in self.pack.blocks if b.id in shown]
        used |= {s for b in blocks for s in b.source_ids}
        by_ai = any(x.ai for x in lines)
        return {
            "lines": [line_out(n, x) for n, x in enumerate(lines, 1)],
            "sources": [i.out() for i in self.pack.items if i.id in used],
            "blocks": [b.out() for b in blocks],
            "searched": [*self.pack.searched, *self.notes],
            "left_out": len(self.left_out),
            "check": "failed" if self.check == "pending" else self.check,
            "by_ai": by_ai,
            "kind": self.plan.kind,
            "made_at": self.now.isoformat(timespec="seconds"),
            # Fast never switches to In depth by itself; it says when that could help.
            "offer_depth": self.question.mode == "fast"
            and self.plan.kind == "data"
            and not by_ai
            and self.trouble is None,
            "next": list(self.found.follow) if self.found else [],
            "error": error,
        }


def _small() -> Line:
    return Line("note", SMALL_LINE, style="small")


def _quietly(raw: Any, reasons: list[str]) -> bool:
    """A line about what is missing that says nothing new goes without a second try."""
    return isinstance(raw, dict) and raw.get("t") == "missing" and "missing" in reasons[0]


def _one_missing(lines: list[Line]) -> list[Line]:
    """What the AI found missing, all in one line where the first of them stood."""
    found = [x for x in lines if x.kind == "missing" and x.ai and x.text.startswith(NOT_FOUND)]
    if len(found) < 2:
        return lines
    about = "; ".join(x.text[len(NOT_FOUND) :].rstrip(".") for x in found)
    found[0].text = f"{NOT_FOUND}{about}."
    return [x for x in lines if x is found[0] or not any(x is y for y in found[1:])]


def lead_words(text: str) -> str:
    """The answer's first sentence in bold, when more follows it."""
    text = text.replace("**", "")
    first, *rest = _SENTENCE.split(text, maxsplit=1)
    return f"**{first}** {rest[0]}" if rest else text


_BLOCK_WORDS = {
    "table": "a table",
    "line": "a line chart",
    "bars": "a bar chart",
    "ranges": "each company's 12-month price range beside its price",
    "score_parts": "what is behind each score",
    "passage": "a page from a filing",
}


def line_out(n: int, line: Line) -> dict[str, Any]:
    return {
        "n": n,
        "kind": line.kind,
        "text": line.text,
        "sources": list(line.sources),
        "block": line.block,
        "style": line.style,
        "label": line.label,
    }
