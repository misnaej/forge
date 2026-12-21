"""Token accounting for ``forge-agent-profile --tokens``.

Every request an agent makes re-sends its whole context, so cost is
dominated by prompt tokens, not output. This module turns Claude Code
transcript records into per-request usage and ranks it. It also defines
the harness-neutral pieces — :class:`TokenUsage`, :class:`SessionTokens`,
:func:`printable`, :func:`nonneg_int` — that the Vibe journal parser in
:mod:`forge.vibe_sessions` reuses for main-session tokens.

Two quirks of the transcript format shape it:

- One API request is written as several records (one per content block),
  each repeating the same ``message.id`` and ``usage``. Usage is counted
  once per message id, or every request is over-counted.
- A request's prompt is ``input + cache_creation + cache_read`` tokens.
  The first request's prompt is the agent's **fixed context** (system
  prompt, FOUNDATION, CLAUDE.md, agent instructions, tool definitions):
  what it pays before doing any work, and again on every later request.

It deliberately imports nothing from :mod:`forge.agent_profile`, which
imports it: records arrive as already-parsed dicts.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, NamedTuple


if TYPE_CHECKING:
    from collections.abc import Iterable


#: A run whose fixed context is at least this share of its prompt tokens,
#: on no more than :data:`FEW_TOOL_CALLS` tool calls, mostly paid to load.
FIXED_SHARE_THRESHOLD: Final = 0.8
FEW_TOOL_CALLS: Final = 3
#: A tool result at least this long (characters) is re-read on every
#: later request of the run.
LARGE_RESULT_CHARS: Final = 20_000
#: A hand-back report's budget, in words. The harness records the
#: report's length in characters, so the budget is estimated at
#: REPORT_CHARS_PER_WORD characters per word and judged by
#: text_budget.length_verdict like every other text budget: over the
#: ceiling warns, past the refusal threshold refuses.
REPORT_WORD_CEILING: Final = 300
#: Characters per word when estimating a hand-back report's length from
#: the character count the harness records.
REPORT_CHARS_PER_WORD: Final = 5
#: Main-session requests made while no skill was active.
NO_SKILL: Final = "(no skill)"
DELEGATION_TOOLS: Final = frozenset({"Agent", "Task"})
_THOUSAND: Final = 1_000
_MILLION: Final = 1_000_000

_HANDBACK_FROM = re.compile(r'<agent-message from="([A-Za-z0-9_-]+)"')


@dataclass
class TokenUsage:
    """Summed request usage for one run, skill, or agent type."""

    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    fixed_tokens: int = 0
    requests: int = 0

    @property
    def prompt_tokens(self) -> int:
        """Tokens sent to the model across all requests."""
        return self.input_tokens + self.cache_write_tokens + self.cache_read_tokens

    @property
    def total_tokens(self) -> int:
        """Prompt plus output tokens."""
        return self.prompt_tokens + self.output_tokens

    @property
    def new_tokens(self) -> int:
        """Tokens not served from cache: fresh input, cache writes, output."""
        return self.input_tokens + self.cache_write_tokens + self.output_tokens

    @property
    def fixed_cost(self) -> int:
        """Prompt tokens spent re-sending the fixed context, every request."""
        return min(self.prompt_tokens, self.fixed_tokens * self.requests)

    @property
    def fixed_share(self) -> float:
        """:attr:`fixed_cost` as a share of prompt tokens (``0`` when none)."""
        prompt = self.prompt_tokens
        return self.fixed_cost / prompt if prompt else 0.0

    def add(self, other: TokenUsage) -> None:
        """Add *other*'s counts into this usage.

        Args:
            other: Usage to add; its fixed context sums too, so an
                aggregate's :attr:`fixed_cost` stays the sum of its runs'.
        """
        for item in fields(self):
            setattr(
                self, item.name, getattr(self, item.name) + getattr(other, item.name)
            )


def printable(text: str) -> str:
    """*text* with every non-printable character turned into a space.

    Args:
        text: A label read from a transcript, which anyone can write.

    Returns:
        The label, safe to print to a terminal.
    """
    return "".join(ch if ch.isprintable() else " " for ch in text)


def nonneg_int(value: object) -> int:
    """A usage field as a non-negative int (``0`` for anything else).

    Args:
        value: The decoded JSON value.

    Returns:
        *value* when it is a non-negative ``int`` (``bool`` excluded), else ``0``.
    """
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


class UsageTally:
    """Adds each request's usage once, however many records repeat it."""

    def __init__(self, seen: set[str] | None = None) -> None:
        """Start an empty tally.

        Args:
            seen: Message ids already counted, shared between tallies that
                split one transcript so a request lands in exactly one;
                a fresh set when omitted.
        """
        self.usage = TokenUsage()
        self._seen: set[str] = set() if seen is None else seen

    def add_record(self, record: dict[str, Any]) -> bool:
        """Count *record*'s usage unless its message was already counted.

        Args:
            record: One assistant transcript record.

        Returns:
            ``True`` when *record* starts a request not seen before; a
            record without a message id always counts as new.
        """
        message = record.get("message")
        if not isinstance(message, dict):
            return False
        message_id = message.get("id")
        if isinstance(message_id, str) and message_id:
            if message_id in self._seen:
                return False
            self._seen.add(message_id)
        usage = message.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        fresh = nonneg_int(usage.get("input_tokens"))
        written = nonneg_int(usage.get("cache_creation_input_tokens"))
        read = nonneg_int(usage.get("cache_read_input_tokens"))
        if self.usage.requests == 0:
            self.usage.fixed_tokens = fresh + written + read
        self.usage.requests += 1
        self.usage.input_tokens += fresh
        self.usage.cache_write_tokens += written
        self.usage.cache_read_tokens += read
        self.usage.output_tokens += nonneg_int(usage.get("output_tokens"))
        return True


def tool_result_chars(block: dict[str, Any]) -> int:
    """Characters a ``tool_result`` block puts back into the conversation.

    Args:
        block: A ``tool_result`` content block.

    Returns:
        The length of its text content, ``0`` when it carries none.
    """
    content = block.get("content")
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(
            len(item.get("text") or "")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        )
    return 0


def _record_text(record: dict[str, Any]) -> str:
    """The plain text a user record carries, for hand-back detection.

    Args:
        record: One transcript record.

    Returns:
        Its string content, or its text blocks joined; ``""`` when none.
    """
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            item["text"]
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        )
    return ""


@dataclass
class SessionTokens:
    """What one main-session transcript says about tokens and delegations."""

    by_skill: dict[str, TokenUsage] = field(default_factory=dict)
    #: Delegating ``tool_use`` id → the skill active when it was issued.
    skill_of_call: dict[str, str] = field(default_factory=dict)
    #: Delegating ``tool_use`` id → characters of the brief it sent.
    brief_chars: dict[str, int] = field(default_factory=dict)
    #: Subagent id → characters of its hand-back report in this session.
    handback_chars: dict[str, int] = field(default_factory=dict)

    @property
    def usage(self) -> TokenUsage:
        """All skills' usage summed."""
        total = TokenUsage()
        for usage in self.by_skill.values():
            total.add(usage)
        return total


def parse_session(records: Iterable[dict[str, Any]]) -> SessionTokens:
    """Split a main-session transcript's tokens by the skill that was active.

    Args:
        records: The session transcript's records, in file order.

    Returns:
        Per-skill usage plus the delegations it made: each brief's size,
        the skill that issued it, and each subagent's hand-back size.
    """
    session = SessionTokens()
    tallies: dict[str, UsageTally] = {}
    for record in records:
        kind = record.get("type")
        if kind == "assistant":
            skill = record.get("attributionSkill")
            skill = printable(skill) if isinstance(skill, str) and skill else NO_SKILL
            tallies.setdefault(skill, UsageTally()).add_record(record)
            _note_delegations(session, record, skill)
        elif kind == "user":
            _note_handback(session, record)
    session.by_skill = {skill: tally.usage for skill, tally in tallies.items()}
    return session


def _note_delegations(
    session: SessionTokens, record: dict[str, Any], skill: str
) -> None:
    """Record each delegation an assistant record makes.

    Args:
        session: The session being built; updated in place.
        record: One assistant record.
        skill: The skill active for it.
    """
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        if block.get("name") not in DELEGATION_TOOLS:
            continue
        call_id = block.get("id")
        tool_input = block.get("input")
        if not isinstance(call_id, str) or not isinstance(tool_input, dict):
            continue
        prompt = tool_input.get("prompt")
        session.skill_of_call[call_id] = skill
        session.brief_chars[call_id] = len(prompt) if isinstance(prompt, str) else 0


def _note_handback(session: SessionTokens, record: dict[str, Any]) -> None:
    """Record a subagent hand-back delivered into the conversation.

    A report can arrive more than once (queued, then delivered); the
    longest copy is kept rather than summing repeats.

    Args:
        session: The session being built; updated in place.
        record: One user record.
    """
    text = _record_text(record)
    match = _HANDBACK_FROM.search(text)
    if match is None:
        return
    agent_id = match.group(1)
    session.handback_chars[agent_id] = max(
        session.handback_chars.get(agent_id, 0), len(text)
    )


#: Label for the main session in :class:`BranchUsageTally`.
MAIN_AGENT: Final = "main"
# `--freshness` / `--verdict` read logs and run no step.
_PRECOMMIT_CALL = re.compile(r"\bforge-precommit\b(?![^\n]*--(?:freshness|verdict))")
_TEST_CALL = re.compile(r"\bforge-smart-test\b")


class BranchEvent(NamedTuple):
    """One transcript record on a branch: when, who, and what it cost."""

    time: datetime | None
    agent_type: str
    #: The transcript it came from — one subagent run, or one main session.
    run: str
    #: The request's usage when the record starts a new request, else ``None``.
    usage: TokenUsage | None
    precommit_runs: int
    test_runs: int
    #: The model that answered, when the record is a request.
    model: str | None = None


@dataclass
class BranchSummary:
    """A branch's events inside one time window, summed."""

    tokens: dict[str, TokenUsage] = field(default_factory=dict)
    #: Agent type → distinct transcripts (runs) with a request in the window.
    runs: dict[str, int] = field(default_factory=dict)
    timestamps: list[datetime] = field(default_factory=list)
    #: ``Bash`` calls running ``forge-precommit`` (read-only probes excluded).
    precommit_runs: int = 0
    #: ``Bash`` calls running ``forge-smart-test``.
    test_runs: int = 0
    #: The model answering most main-session requests; ``None`` if unknown.
    model: str | None = None


def _bash_counts(record: dict[str, Any]) -> tuple[int, int]:
    """``(precommit, smart-test)`` ``Bash`` calls an assistant record makes.

    Args:
        record: One assistant record.

    Returns:
        The two counts.
    """
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    precommit = tests = 0
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict) or block.get("name") != "Bash":
            continue
        tool_input = block.get("input")
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if block.get("type") == "tool_use" and isinstance(command, str):
            precommit += bool(_PRECOMMIT_CALL.search(command))
            tests += bool(_TEST_CALL.search(command))
    return precommit, tests


def _model(record: dict[str, Any]) -> str | None:
    """The model an assistant record names; ``None`` for synthetic or absent.

    Args:
        record: One assistant record.

    Returns:
        The printable model id.
    """
    message = record.get("message")
    model = message.get("model") if isinstance(message, dict) else None
    if not isinstance(model, str) or not model or model.startswith("<"):
        return None
    return printable(model)


def _in_window(
    time: datetime | None, after: datetime | None, until: datetime | None
) -> bool:
    """Whether *time* falls in ``after < time <= until``.

    Args:
        time: An event time, ``None`` when the record carried none.
        after: Exclusive lower bound, or ``None``.
        until: Inclusive upper bound, or ``None``.

    Returns:
        ``True`` inside the window; a timeless event only when unbounded.
    """
    if time is None:
        return after is None and until is None
    return (after is None or time > after) and (until is None or time <= until)


class BranchUsageTally:
    """Every transcript record per git branch, for windowed per-PR sums.

    Claude Code stamps every record with the checkout's ``gitBranch``, so a
    branch's cost is the sum of the requests made while it was checked out
    — main session and helpers alike. Records are kept, not pre-summed: a
    branch name reused by a later PR is split by merge time when read
    (:meth:`summary`). One shared seen-set counts each request once.
    """

    def __init__(self) -> None:
        """Start an empty tally."""
        self._seen: set[str] = set()
        self.events: dict[str, list[BranchEvent]] = {}

    def add_transcript(
        self, records: Iterable[dict[str, Any]], agent_type: str, run: str
    ) -> None:
        """Keep one transcript's records under the branches they ran on.

        Args:
            records: The transcript's records, in file order.
            agent_type: Who wrote it — :data:`MAIN_AGENT` or a subagent type.
            run: The transcript's identity (session or agent id).
        """
        label = printable(agent_type) or "?"
        for record in records:
            branch = record.get("gitBranch")
            kind = record.get("type")
            if not isinstance(branch, str) or not branch:
                continue
            if kind not in {"assistant", "user"}:
                continue
            usage = precommit = tests = model = None
            if kind == "assistant":
                request = UsageTally(self._seen)
                usage = request.usage if request.add_record(record) else None
                precommit, tests = _bash_counts(record)
                model = _model(record) if usage is not None else None
            self.events.setdefault(printable(branch), []).append(
                BranchEvent(
                    parse_ts(record.get("timestamp")),
                    label,
                    run,
                    usage,
                    precommit or 0,
                    tests or 0,
                    model,
                )
            )

    def branches_with_usage(self) -> set[str]:
        """Branches with at least one request.

        Returns:
            The branch names.
        """
        return {
            branch
            for branch, events in self.events.items()
            if any(e.usage is not None for e in events)
        }

    def summary(
        self,
        branch: str,
        *,
        after: datetime | None = None,
        until: datetime | None = None,
    ) -> BranchSummary | None:
        """Sum *branch*'s events with ``after < time <= until``.

        Args:
            branch: The branch.
            after: Exclusive lower bound; unbounded when ``None``.
            until: Inclusive upper bound; unbounded when ``None``.

        Returns:
            The summary, or ``None`` when no event falls in the window.
            Events without a time count only when both bounds are ``None``.
        """
        picked = [
            e for e in self.events.get(branch, []) if _in_window(e.time, after, until)
        ]
        if not picked:
            return None
        out = BranchSummary()
        run_ids: dict[str, set[str]] = {}
        models: Counter[str] = Counter()
        for event in picked:
            if event.time is not None:
                out.timestamps.append(event.time)
            out.precommit_runs += event.precommit_runs
            out.test_runs += event.test_runs
            if event.usage is not None:
                out.tokens.setdefault(event.agent_type, TokenUsage()).add(event.usage)
                run_ids.setdefault(event.agent_type, set()).add(event.run)
            if event.model and event.agent_type == MAIN_AGENT:
                models[event.model] += 1
        out.runs = {agent: len(ids) for agent, ids in run_ids.items()}
        out.model = models.most_common(1)[0][0] if models else None
        return out

    def daily(self, branch: str) -> dict[tuple[str, str], TokenUsage]:
        """*branch*'s usage per ``(UTC day, agent type)``.

        Args:
            branch: The branch.

        Returns:
            Usage per key; requests without a time are left out.
        """
        days: dict[tuple[str, str], TokenUsage] = {}
        for event in self.events.get(branch, []):
            if event.usage is None or event.time is None:
                continue
            key = (event.time.date().isoformat(), event.agent_type)
            days.setdefault(key, TokenUsage()).add(event.usage)
        return days


def parse_ts(value: object) -> datetime | None:
    """A transcript ``timestamp`` as an aware UTC datetime, ``None`` if absent.

    Args:
        value: The raw field.

    Returns:
        The parsed time, or ``None`` when *value* is not ISO-8601.
    """
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True)
class TokenRow:
    """One ranked line: an agent type or a skill, and what it cost."""

    label: str
    runs: int
    usage: TokenUsage
    #: Characters of the runs' reports back to their caller (0 when unknown).
    report_chars: int = 0


@dataclass(frozen=True)
class WasteFlag:
    """One mechanical waste finding, with the tokens it concerns."""

    kind: str
    run_label: str
    detail: str
    tokens: int


def rank(rows: Iterable[TokenRow]) -> list[TokenRow]:
    """Order rows by total tokens, costliest first.

    Args:
        rows: Rows to order.

    Returns:
        The rows, costliest first.
    """
    return sorted(rows, key=lambda row: -row.usage.total_tokens)


def fmt_tokens(count: int) -> str:
    """Compact token count: ``950``, ``42k``, ``3.1M``.

    Args:
        count: A token count.

    Returns:
        The formatted count.
    """
    if count >= _MILLION:
        return f"{count / _MILLION:.1f}M"
    if count >= _THOUSAND:
        return f"{count / _THOUSAND:.0f}k"
    return str(count)


def _table(title: str, rows: list[TokenRow]) -> list[str]:
    """A ranked token table.

    Args:
        title: The section heading.
        rows: Rows, already ranked.

    Returns:
        The table's report lines, including a trailing blank line.
    """
    header = (
        f"{'':<34} {'runs':>5} {'total':>7} {'per run':>8} "
        f"{'fixed ctx':>9} {'fixed %':>7} {'output':>7} {'avg report':>10}"
    )
    lines = [title, header]
    for row in rows:
        usage = row.usage
        per_run = usage.total_tokens // row.runs if row.runs else 0
        fixed_each = usage.fixed_tokens // row.runs if row.runs else 0
        report = (
            f"{row.report_chars // row.runs} ch"
            if row.report_chars and row.runs
            else "-"
        )
        lines.append(
            f"{row.label[:34]:<34} {row.runs:>5} {fmt_tokens(usage.total_tokens):>7} "
            f"{fmt_tokens(per_run):>8} {fmt_tokens(fixed_each):>9} "
            f"{usage.fixed_share:>6.0%} "
            f"{fmt_tokens(usage.output_tokens):>7} {report:>10}"
        )
    return [*lines, ""]


@dataclass(frozen=True)
class TokenReport:
    """Everything the ``--tokens`` view shows, already ranked."""

    #: Subagent usage per agent type.
    by_type: list[TokenRow]
    #: Subagent usage per skill that launched it.
    by_caller: list[TokenRow]
    #: Main-session usage per active skill.
    by_skill: list[TokenRow]
    #: Waste findings, largest first (capped).
    flags: list[WasteFlag]
    #: Findings before the cap.
    flag_total: int
    #: Subagent runs left out for want of token data.
    unknown_runs: int
    #: ``(delegations, brief chars, hand-back chars)``.
    delegation: tuple[int, int, int]


def render_token_report(report: TokenReport) -> str:
    """Render the ``--tokens`` report.

    Args:
        report: The ranked rows, flags and counts to show.

    Returns:
        The report text.
    """
    by_type, by_caller, by_skill = report.by_type, report.by_caller, report.by_skill
    flags, unknown_runs = report.flags, report.unknown_runs
    if not by_type and not by_skill:
        return (
            "No token data found — token counts come from Claude Code "
            "transcripts under ~/.claude/projects/ and Vibe session journals "
            "under ~/.vibe/logs/session/unified/."
        )
    lines = ["Token profile (fixed ctx = prompt before the first tool call)", ""]
    if by_type:
        lines += _table("Subagents, per agent type:", by_type)
    if by_caller:
        lines += _table("Subagents, per skill that launched them:", by_caller)
    if by_skill:
        lines += _table("Main session, per active skill:", by_skill)
    calls, briefs, handbacks = report.delegation
    if calls:
        lines += [
            (
                f"Delegations: {calls} — briefs {fmt_tokens(briefs)} chars sent, "
                f"reports {fmt_tokens(handbacks)} chars returned into the main "
                "conversation (re-read on every later request)."
            ),
            "",
        ]
    if unknown_runs:
        lines += [f"{unknown_runs} run(s) without token data left out.", ""]
    shown = f" (largest {len(flags)} shown)" if report.flag_total > len(flags) else ""
    lines.append(f"Waste flags: {report.flag_total}{shown}")
    lines += [
        f"  {fmt_tokens(flag.tokens):>6}  {flag.kind}: {flag.detail}"
        f"  [{flag.run_label}]"
        for flag in flags
    ]
    return "\n".join(lines)
