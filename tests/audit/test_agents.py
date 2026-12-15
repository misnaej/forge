"""Tests for ``forge.audit.agents`` — agent-template audit."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

from forge.audit import agents as audit_agents
from forge.audit.common import Severity, strip_code_blocks
from forge.git_utils import code_health_dir


if TYPE_CHECKING:
    import pytest


# ---------------------------------------------------------------------------
# Frontmatter parsing
# ---------------------------------------------------------------------------


def test_split_frontmatter_extracts_simple_key_value() -> None:
    """Simple `key: value` lines land in the dict as strings."""
    text = "---\nname: foo\nmodel: sonnet\n---\nbody\n"
    fm, body = audit_agents._split_frontmatter(text)
    assert fm == {"name": "foo", "model": "sonnet"}
    assert body == "body\n"


def test_split_frontmatter_extracts_list_blocks() -> None:
    """`key:` followed by `- item` lines becomes a tuple."""
    text = "---\nname: foo\ntools:\n  - Bash\n  - Read\n---\nbody\n"
    fm, body = audit_agents._split_frontmatter(text)
    assert fm["tools"] == ("Bash", "Read")
    assert body == "body\n"


def test_split_frontmatter_no_block_returns_empty_dict() -> None:
    """A file without frontmatter returns empty dict + full text."""
    text = "# Header\nbody only\n"
    fm, body = audit_agents._split_frontmatter(text)
    assert fm == {}
    assert body == text


# ---------------------------------------------------------------------------
# Per-agent check functions
# ---------------------------------------------------------------------------


def _agent_doc(
    *,
    body: str = "",
    frontmatter: dict[str, object] | None = None,
    path: str = "agents/test.md",
) -> audit_agents.AgentDoc:
    """Build an ``AgentDoc`` directly for unit tests.

    Args:
        body: Body text (also used for ``body_no_code`` — no code stripping).
        frontmatter: Optional frontmatter dict; defaults to empty.
        path: Repo-relative path to record.

    Returns:
        Synthetic ``AgentDoc`` suitable for the check functions.
    """
    return audit_agents.AgentDoc(
        path=path,
        frontmatter=frontmatter or {},
        body=body,
        body_no_code=body,
    )


def test_check_word_count_high_above_hard_cap() -> None:
    """Bodies over WORD_CAP_HIGH yield a HIGH finding."""
    long_body = " ".join(["word"] * (audit_agents.WORD_CAP_HIGH + 10))
    findings = audit_agents._check_word_count(_agent_doc(body=long_body))
    assert len(findings) == 1
    assert findings[0].severity == Severity.HIGH


def test_check_word_count_medium_above_target() -> None:
    """Bodies in 800..1500 yield a MEDIUM finding."""
    body = " ".join(["word"] * (audit_agents.WORD_CAP_MEDIUM + 10))
    findings = audit_agents._check_word_count(_agent_doc(body=body))
    assert len(findings) == 1
    assert findings[0].severity == Severity.MEDIUM


def test_check_word_count_clean_below_target() -> None:
    """Bodies under 800 yield zero findings."""
    body = " ".join(["word"] * 100)
    assert audit_agents._check_word_count(_agent_doc(body=body)) == []


def test_check_frontmatter_flags_missing_keys() -> None:
    """One HIGH per missing required key."""
    findings = audit_agents._check_frontmatter(_agent_doc(frontmatter={"name": "x"}))
    missing_keys = {f.message for f in findings}
    assert any("description" in m for m in missing_keys)
    assert any("tools" in m for m in missing_keys)
    assert any("model" in m for m in missing_keys)


def test_check_description_shape_flags_role_label() -> None:
    """Role-shaped descriptions yield a MEDIUM finding."""
    fm = {"description": "Agent for performing checks."}
    findings = audit_agents._check_description_shape(_agent_doc(frontmatter=fm))
    assert len(findings) == 1
    assert findings[0].severity == Severity.MEDIUM


def test_check_description_shape_accepts_routing_trigger() -> None:
    """'Use proactively when …' shape yields zero findings."""
    fm = {"description": "Use proactively when CI fails on docstring drift."}
    assert audit_agents._check_description_shape(_agent_doc(frontmatter=fm)) == []


def test_check_reporter_tools_flags_write_edit() -> None:
    """Reporter agents must not carry Write/Edit tools."""
    fm = {
        "description": "Reviews PR diffs for security issues.",
        "tools": ("Read", "Edit", "Write"),
    }
    doc = _agent_doc(frontmatter=fm, path="agents/security-checker.md")
    findings = audit_agents._check_reporter_tools(
        doc,
        frozenset(audit_agents.REPORTER_AGENT_NAMES),
        frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
    )
    assert {f.severity for f in findings} == {Severity.MEDIUM}
    assert any("'Edit'" in f.message for f in findings)
    assert any("'Write'" in f.message for f in findings)


def test_check_reporter_tools_skips_actor() -> None:
    """Actors (name not in REPORTER_AGENT_NAMES) are exempt."""
    fm = {
        "description": "Applies ruff fixes and commits the result.",
        "tools": ("Read", "Edit", "Write"),
    }
    doc = _agent_doc(frontmatter=fm, path="agents/pr-manager.md")
    assert (
        audit_agents._check_reporter_tools(
            doc,
            frozenset(audit_agents.REPORTER_AGENT_NAMES),
            frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
        )
        == []
    )


def test_check_reporter_tools_skips_reporter_with_artifact() -> None:
    """Reporter-with-artifact agents are exempt from the Write/Edit ban."""
    for name in audit_agents._REPORTER_WITH_ARTIFACT_NAMES:
        fm = {
            "description": "Reviews and produces an artifact file.",
            "tools": ("Read", "Edit", "Write"),
        }
        doc = _agent_doc(frontmatter=fm, path=f"agents/{name}.md")
        assert (
            audit_agents._check_reporter_tools(
                doc,
                frozenset(audit_agents.REPORTER_AGENT_NAMES),
                frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
            )
            == []
        )


def test_is_reporter_agent_matches_allowlist() -> None:
    """Filename stem in REPORTER_AGENT_NAMES → True."""
    reporters = frozenset(audit_agents.REPORTER_AGENT_NAMES)
    for name in audit_agents.REPORTER_AGENT_NAMES:
        assert audit_agents._is_reporter_agent(
            _agent_doc(path=f"agents/{name}.md"), reporters
        )


def test_is_reporter_agent_rejects_other_names() -> None:
    """Names outside the allowlist → False, even with reporter-shaped desc."""
    fm = {"description": "Reviews and reports on the diff."}
    doc = _agent_doc(frontmatter=fm, path="agents/pr-manager.md")
    assert not audit_agents._is_reporter_agent(
        doc, frozenset(audit_agents.REPORTER_AGENT_NAMES)
    )


def test_check_reporter_verified_at_flags_missing_header() -> None:
    """Reporter agent body without `verified-at:` yields one MEDIUM finding."""
    doc = _agent_doc(
        body="## Output\nplain report with no contract\n",
        path="agents/design-checker.md",
    )
    findings = audit_agents._check_reporter_verified_at(
        doc, frozenset(audit_agents.REPORTER_AGENT_NAMES)
    )
    assert len(findings) == 1
    assert findings[0].severity == Severity.MEDIUM
    assert "verified-at" in findings[0].message


def test_check_reporter_verified_at_passes_when_header_present() -> None:
    """Body containing `verified-at:` yields zero findings."""
    body = "## Output\nFirst line: verified-at: <sha> (PR #N, branch x)\n"
    doc = _agent_doc(body=body, path="agents/security-checker.md")
    assert (
        audit_agents._check_reporter_verified_at(
            doc, frozenset(audit_agents.REPORTER_AGENT_NAMES)
        )
        == []
    )


def test_check_reporter_verified_at_skips_non_reporter() -> None:
    """Agents not in REPORTER_AGENT_NAMES are not subject to the contract."""
    doc = _agent_doc(body="no verified-at here\n", path="agents/pr-manager.md")
    assert (
        audit_agents._check_reporter_verified_at(
            doc, frozenset(audit_agents.REPORTER_AGENT_NAMES)
        )
        == []
    )


def test_check_header_contract_flags_named_agent_missing_header() -> None:
    """An agent in *names* whose body lacks *header* yields one MEDIUM finding."""
    doc = _agent_doc(
        body="## Output\nplain report, no header at all\n",
        path="agents/prior-art.md",
    )
    findings = audit_agents._check_header_contract(
        doc,
        frozenset(audit_agents.PRIOR_ART_AGENT_NAMES),
        header="prior-art-searched:",
        rationale="the refusal contract depends on it",
    )
    assert len(findings) == 1
    assert findings[0].severity == Severity.MEDIUM
    assert "prior-art-searched:" in findings[0].message
    assert "the refusal contract depends on it" in findings[0].message


def test_check_header_contract_passes_when_header_present() -> None:
    """An agent whose body contains *header* yields zero findings."""
    doc = _agent_doc(
        body="## Output\nprior-art-searched: <hash> (3 queries)\n",
        path="agents/prior-art.md",
    )
    findings = audit_agents._check_header_contract(
        doc,
        frozenset(audit_agents.PRIOR_ART_AGENT_NAMES),
        header="prior-art-searched:",
        rationale="the refusal contract depends on it",
    )
    assert findings == []


def test_check_header_contract_skips_agent_outside_names() -> None:
    """An agent not in *names* is exempt regardless of body content."""
    doc = _agent_doc(
        body="## Output\nno header of any kind here\n",
        path="agents/pr-manager.md",
    )
    findings = audit_agents._check_header_contract(
        doc,
        frozenset(audit_agents.PRIOR_ART_AGENT_NAMES),
        header="prior-art-searched:",
        rationale="the refusal contract depends on it",
    )
    assert findings == []


def test_check_reporter_verified_at_uses_shared_header_contract_helper() -> None:
    """_check_reporter_verified_at still flags a reporter missing verified-at:.

    Regression guard for the shared-helper wiring: `_check_reporter_verified_at`
    now delegates to `_check_header_contract`, so this exercises that the
    delegation preserves the original reporter contract rather than
    duplicating it as a separate check.
    """
    doc = _agent_doc(
        body="## Output\nno contract header present\n",
        path="agents/design-checker.md",
    )
    findings = audit_agents._check_reporter_verified_at(
        doc, frozenset(audit_agents.REPORTER_AGENT_NAMES)
    )
    assert len(findings) == 1
    assert findings[0].severity == Severity.MEDIUM
    assert "verified-at:" in findings[0].message


def test_check_reporter_tools_flags_prior_art_agent_holding_write() -> None:
    """A prior-art agent doc with Write in tools gets the reporter-tools MEDIUM.

    Regression on the REAL wiring: `_per_agent_findings` is called with only
    the BASE reporter set — the prior-art union happens inside it. Dropping
    `| prior_art` from `_per_agent_findings` makes this fail, which a
    caller-supplied union could not detect.
    """
    fm = {
        "description": "Searches the API digest before a new helper is written.",
        "tools": ("Read", "Grep", "Write"),
    }
    doc = _agent_doc(frontmatter=fm, path="agents/prior-art.md")
    findings = audit_agents._per_agent_findings(
        doc,
        set(),
        frozenset(audit_agents.REPORTER_AGENT_NAMES),
        frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
    )
    tool_findings = [f for f in findings if "'Write'" in f.message]
    assert tool_findings
    assert {f.severity for f in tool_findings} == {Severity.MEDIUM}


def test_check_required_sections_flags_missing() -> None:
    """Body missing required H2s yields one LOW per missing section."""
    body = "# Agent\n\nparagraph\n\n## Workflow\nstep\n"
    findings = audit_agents._check_required_sections(_agent_doc(body=body))
    messages = {f.message for f in findings}
    assert any("Scope Boundaries" in m for m in messages)
    assert any("Output" in m for m in messages)
    assert any("Success Criteria" in m for m in messages)
    assert not any("Workflow" in m for m in messages)


# ---------------------------------------------------------------------------
# _check_section_order — canonical H2 sections in template order
# ---------------------------------------------------------------------------


def test_check_section_order_in_order_returns_empty() -> None:
    """All four canonical sections present in template order yield []."""
    body = (
        "# Agent\n\n"
        "## Workflow\nstep\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Output\ntext\n\n"
        "## Success Criteria\ntext\n"
    )
    assert audit_agents._check_section_order(_agent_doc(body=body)) == []


def test_check_section_order_flags_swapped_pair() -> None:
    """Swapping one adjacent pair yields exactly one LOW finding naming it."""
    body = (
        "# Agent\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Workflow\nstep\n\n"
        "## Output\ntext\n\n"
        "## Success Criteria\ntext\n"
    )
    doc = _agent_doc(body=body, path="agents/swapped.md")
    findings = audit_agents._check_section_order(doc)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.severity == Severity.LOW
    assert finding.path == doc.path
    assert finding.line == 0
    assert "canonical sections out of template order: found" in finding.message
    assert "'## Scope Boundaries' → '## Workflow'" in finding.message
    assert "(see _TEMPLATE.md)" in finding.message


def test_check_section_order_missing_section_not_double_reported() -> None:
    """A missing section alone is not a section-order finding.

    The remaining three sections in template order yield no finding; a
    present-but-out-of-order subset yields exactly one finding that does
    not name the absent section — that's `_check_required_sections`'s job.
    """
    in_order_body = (
        "# Agent\n\n"
        "## Workflow\nstep\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Success Criteria\ntext\n"
    )
    assert audit_agents._check_section_order(_agent_doc(body=in_order_body)) == []

    out_of_order_body = (
        "# Agent\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Workflow\nstep\n\n"
        "## Success Criteria\ntext\n"
    )
    findings = audit_agents._check_section_order(_agent_doc(body=out_of_order_body))
    assert len(findings) == 1
    assert "Output" not in findings[0].message


def test_check_section_order_body_startswith_first_section() -> None:
    """A body beginning with the first section (no leading newline) is in order."""
    body = (
        "## Workflow\nstep\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Output\ntext\n\n"
        "## Success Criteria\ntext\n"
    )
    assert audit_agents._check_section_order(_agent_doc(body=body)) == []


def test_check_section_order_all_sections_missing_returns_empty() -> None:
    """A body with none of the canonical sections yields []."""
    body = "# Agent\n\nno canonical sections here\n"
    assert audit_agents._check_section_order(_agent_doc(body=body)) == []


def test_check_required_sections_heading_inside_fence_counts_missing() -> None:
    """A heading swallowed by a code fence does not count as present.

    Matches against `body_no_code`: `strip_code_blocks` removes the
    fenced ``## Output`` entirely, so it is missing exactly like a
    section that was never written.
    """
    body = (
        "# Agent\n\n"
        "## Workflow\nstep\n\n"
        "## Scope Boundaries\ntext\n\n"
        "```\n## Output\nfenced content\n```\n\n"
        "## Success Criteria\ntext\n\n"
        "## Output style (always)\nterse\n"
    )
    doc = audit_agents.AgentDoc(
        path="agents/fenced.md",
        frontmatter={},
        body=body,
        body_no_code=strip_code_blocks(body),
    )
    findings = audit_agents._check_required_sections(doc)
    assert len(findings) == 1
    assert "'## Output'" in findings[0].message


def test_check_section_order_ignores_fenced_heading() -> None:
    """A heading duplicated inside a later code fence is not a phantom position.

    All four canonical sections appear once, in template order; a fenced
    block re-mentioning ``## Workflow`` is stripped before position
    comparison, so it cannot create a false out-of-order finding.
    """
    body = (
        "# Agent\n\n"
        "## Workflow\nstep\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Output\ntext\n\n"
        "## Success Criteria\ntext\n\n"
        "```\n## Workflow\nfenced duplicate\n```\n"
    )
    doc = audit_agents.AgentDoc(
        path="agents/fenced.md",
        frontmatter={},
        body=body,
        body_no_code=strip_code_blocks(body),
    )
    assert audit_agents._check_section_order(doc) == []


def test_per_agent_findings_includes_section_order_finding() -> None:
    """`_per_agent_findings` surfaces the section-order finding end to end."""
    fm = {
        "name": "test",
        "description": "Use proactively when validating agent files.",
        "tools": ("Read",),
        "model": "haiku",
    }
    body = (
        "# Agent\n\n"
        "## Scope Boundaries\ntext\n\n"
        "## Workflow\nstep\n\n"
        "## Output\ntext\n\n"
        "## Success Criteria\ntext\n"
    )
    doc = _agent_doc(body=body, frontmatter=fm, path="agents/test.md")
    findings = audit_agents._per_agent_findings(
        doc,
        set(),
        frozenset(audit_agents.REPORTER_AGENT_NAMES),
        frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
    )
    assert any("out of template order" in f.message for f in findings)


def test_per_agent_findings_flags_advisor_holding_mutating_tool() -> None:
    """An advisor agent (perf-optimizer) holding Write gets the reporter-tools MEDIUM.

    Regression on the REAL wiring: `_per_agent_findings` is called with only
    the BASE reporter set — the advisor union happens inside it. Dropping
    `| advisors` from `_per_agent_findings` makes this fail, which a
    caller-supplied union could not detect.
    """
    fm = {
        "description": "Use proactively when asked to optimize hot paths.",
        "tools": ("Read", "Bash", "Write"),
    }
    doc = _agent_doc(frontmatter=fm, path="agents/perf-optimizer.md")
    findings = audit_agents._per_agent_findings(
        doc,
        set(),
        frozenset(audit_agents.REPORTER_AGENT_NAMES),
        frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
    )
    tool_findings = [f for f in findings if "'Write'" in f.message]
    assert tool_findings
    assert {f.severity for f in tool_findings} == {Severity.MEDIUM}


def test_shipped_perf_optimizer_agent_passes_advisor_checks() -> None:
    """The real shipped `agents/perf-optimizer.md` carries no mutating tool.

    Parses the actual file on disk (not a synthetic doc) so a future edit
    that adds `Write`/`Edit` to its `tools:` list, or removes it from
    `ADVISOR_AGENT_NAMES`, is caught end to end.
    """
    root = Path(__file__).parents[2]
    doc = audit_agents._parse_agent(root / "agents" / "perf-optimizer.md", root)
    reporters, artifact_reporters = audit_agents._effective_reporter_sets(root)
    findings = audit_agents._per_agent_findings(
        doc, set(), reporters, artifact_reporters
    )
    assert not any("mutating tool" in f.message for f in findings)
    assert not any("verified-at:" in f.message for f in findings)


def test_shipped_agents_stay_under_word_hard_cap() -> None:
    """No shipped agent exceeds the `_TEMPLATE.md` 1500-word hard cap.

    The audit only reports an over-cap agent, so without this test agent
    docs grow past the cap unnoticed. Counting goes through the audit's
    own check, so the test and `forge-audit-agents` cannot disagree.
    """
    root = Path(__file__).parents[2]
    agents = audit_agents._iter_agent_files(root, [root / "agents"])
    assert agents, "no shipped agents found — the cap check would pass vacuously"
    over_cap = [
        finding
        for path in agents
        for finding in audit_agents._check_word_count(
            audit_agents._parse_agent(path, root)
        )
        if finding.severity is Severity.HIGH
    ]
    assert not over_cap, [f"{f.path}: {f.message}" for f in over_cap]


def test_word_cap_findings_returns_only_hard_cap_breaches(tmp_path: Path) -> None:
    """Behavior: word_cap_findings yields HIGH findings for docs over the cap only."""
    big = tmp_path / "skills" / "big"
    big.mkdir(parents=True)
    (big / "SKILL.md").write_text(
        "---\nname: big\n---\n\n" + "word " * 1600, encoding="utf-8"
    )
    medium = tmp_path / "skills" / "medium"
    medium.mkdir(parents=True)
    (medium / "SKILL.md").write_text(
        "---\nname: medium\n---\n\n" + "word " * 900, encoding="utf-8"
    )

    findings = audit_agents.word_cap_findings(tmp_path)

    assert len(findings) == 1
    assert findings[0].severity is Severity.HIGH
    assert findings[0].path.endswith("big/SKILL.md")


def test_shipped_skills_stay_under_word_hard_cap() -> None:
    """No shipped skill exceeds the 1500-word HARD ceiling (test-enforced).

    Mirrors the agent cap test: the audit only reports an over-cap skill,
    so without this test skill docs grow past the ceiling unnoticed.
    Generated copies are skipped via the ownership ledger, exactly as in
    the audit itself, so each skill is counted once.
    """
    root = Path(__file__).parents[2]
    paths, _generated = audit_agents._split_generated(
        root, audit_agents._iter_skill_files(root)
    )
    assert paths, "no shipped skills found — the cap check would pass vacuously"
    over_cap = [
        finding
        for path in paths
        for finding in audit_agents._check_skill_word_count(
            path.relative_to(root).as_posix(), path.read_text(encoding="utf-8")
        )
        if finding.severity is Severity.HIGH
    ]
    assert not over_cap, [f"{f.path}: {f.message}" for f in over_cap]


# ---------------------------------------------------------------------------
# _sanitize_fragment — trust-boundary guard for code_health/audit_agents.log
#
# Consumer-authored `.claude/agents/*.md` frontmatter reaches the log via
# this helper, and code_health/*.log is trusted ground truth for other
# forge agents (FOUNDATION §13). These cases exercise the injection and
# truncation contract directly.
# ---------------------------------------------------------------------------


def test_sanitize_fragment_escapes_embedded_newline() -> None:
    r"""A crafted value with an embedded newline is neutralized.

    A raw newline in a log line lets a crafted frontmatter value forge a
    fake finding row. `repr()` renders it as the two-character escape
    `\\n`, not an actual line break, so the injected text stays inside
    one log line.
    """
    payload = "Edit\nINJECTED: fake finding"
    result = audit_agents._sanitize_fragment(payload)
    assert "\\n" in result
    assert "\n" not in result


def test_sanitize_fragment_escapes_ansi_control_sequence() -> None:
    r"""A crafted value with an ANSI escape sequence is neutralized.

    Raw control bytes (e.g. terminal color codes) could make a log line
    misrender or hide content when viewed in a terminal. `repr()`
    escapes the control byte to its printable `\\x1b` form.
    """
    payload = "\x1b[31mEdit"
    result = audit_agents._sanitize_fragment(payload)
    assert "\\x1b" in result
    assert "\x1b" not in result


def test_sanitize_fragment_truncates_over_limit_with_ellipsis() -> None:
    """A value beyond the default 40-char limit is clipped with an ellipsis.

    Matches the implementation's exact contract: the first `limit`
    characters plus a trailing `…` marker, then `repr()`-quoted — so an
    unbounded crafted value can't blow out the log line length.
    """
    payload = "x" * 50
    result = audit_agents._sanitize_fragment(payload)
    expected = repr(payload[:40] + "…")
    assert result == expected
    assert "x" * 41 not in result  # the 41st original char never appears


def test_sanitize_fragment_leaves_short_value_unclipped() -> None:
    """A value at or under the limit is repr-quoted without an ellipsis."""
    payload = "Read"
    result = audit_agents._sanitize_fragment(payload)
    assert result == repr(payload)
    assert "…" not in result


def test_check_reporter_tools_crafted_decoy_never_reaches_message() -> None:
    """A crafted, injection-shaped decoy tool name is filtered, not logged.

    Mirrors `test_check_reporter_tools_flags_write_edit` but adds a decoy
    tool that *looks* like `"Edit"` plus an injected fake-finding line.
    `_check_reporter_tools` matches tool names by exact equality against
    `REPORTER_FORBIDDEN_TOOLS`, so the decoy never matches and never
    reaches `_sanitize_fragment` / the finding message — only the
    genuine `"Edit"` entry does, quoted as plain `repr()` output.
    """
    fm = {
        "description": "Reviews PR diffs for security issues.",
        "tools": ("Read", "Edit", "Edit\nINJECTED: fake finding"),
    }
    doc = _agent_doc(frontmatter=fm, path="agents/security-checker.md")
    findings = audit_agents._check_reporter_tools(
        doc,
        frozenset(audit_agents.REPORTER_AGENT_NAMES),
        frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES),
    )
    assert len(findings) == 1
    assert findings[0].message.count("mutating tool") == 1
    assert "'Edit'" in findings[0].message
    assert "INJECTED" not in findings[0].message


# ---------------------------------------------------------------------------
# Shared-substring detection
# ---------------------------------------------------------------------------


def test_ngrams_returns_token_windows() -> None:
    """Sliding windows of size n cover every position."""
    out = audit_agents._ngrams(["a", "b", "c", "d"], 2)
    assert out == {"a b", "b c", "c d"}


def test_check_foundation_restatements_flags_shared_8gram() -> None:
    """Body containing an 8-token foundation substring is flagged HIGH."""
    foundation_text = "The C901 limit applies to McCabe complexity in functions today."
    ngrams = audit_agents._ngrams(
        audit_agents._tokens(foundation_text), audit_agents.SHARED_TOKEN_MIN
    )
    body = (
        "Note: the c901 limit applies to mccabe complexity "
        "in functions today as policy."
    )
    findings = audit_agents._check_foundation_restatements(
        _agent_doc(body=body), ngrams
    )
    assert len(findings) == 1
    assert findings[0].severity == Severity.HIGH


def test_check_foundation_restatements_clean_when_no_overlap() -> None:
    """Disjoint content yields zero findings."""
    ngrams = audit_agents._ngrams(
        audit_agents._tokens("Some unrelated FOUNDATION sentences about CI."),
        audit_agents.SHARED_TOKEN_MIN,
    )
    body = " ".join(["agent"] * 30)
    assert (
        audit_agents._check_foundation_restatements(_agent_doc(body=body), ngrams) == []
    )


def test_cross_agent_duplicates_flags_shared_ngrams_across_pair() -> None:
    """An 8-token substring shared by two agents flags both."""
    shared = "this exact phrase repeats across two distinct agent files"
    agents = [
        _agent_doc(body=f"x x x {shared} y y y", path="agents/a.md"),
        _agent_doc(body=f"z z z {shared} w w w", path="agents/b.md"),
    ]
    findings = audit_agents._cross_agent_duplicate_findings(agents)
    paths = {f.path for f in findings}
    assert paths == {"agents/a.md", "agents/b.md"}


def test_cross_agent_duplicates_clean_when_no_overlap() -> None:
    """Disjoint agents yield zero cross-duplicate findings."""
    agents = [
        _agent_doc(
            body="alpha beta gamma delta epsilon zeta eta theta", path="agents/a.md"
        ),
        _agent_doc(body="iota kappa lambda mu nu xi omicron pi", path="agents/b.md"),
    ]
    assert audit_agents._cross_agent_duplicate_findings(agents) == []


_SHARED_BLOCK = "this exact generated block repeats across every consumer agent file"


def test_cross_agent_duplicates_ignores_text_inside_generated_markers() -> None:
    """A block both agents carry between matching markers is not flagged."""
    agents = [
        _agent_doc(
            body=(
                f"alpha beta\n<!-- team:shared start -->\n{_SHARED_BLOCK}\n"
                "<!-- team:shared end -->\ngamma delta"
            ),
            path="agents/a.md",
        ),
        _agent_doc(
            body=(
                f"<!-- TEAM:shared begin -->{_SHARED_BLOCK}"
                "<!--team:shared END--> epsilon"
            ),
            path="agents/b.md",
        ),
    ]
    assert audit_agents._cross_agent_duplicate_findings(agents) == []


def test_cross_agent_duplicates_still_flags_same_block_outside_markers() -> None:
    """The same block outside markers in one agent is still copied text."""
    agents = [
        _agent_doc(
            body=f"<!-- team:shared start -->{_SHARED_BLOCK}<!-- team:shared end -->",
            path="agents/a.md",
        ),
        _agent_doc(body=f"intro {_SHARED_BLOCK}", path="agents/b.md"),
        _agent_doc(body=f"other {_SHARED_BLOCK}", path="agents/c.md"),
    ]
    paths = {f.path for f in audit_agents._cross_agent_duplicate_findings(agents)}
    assert paths == {"agents/b.md", "agents/c.md"}


def test_strip_generated_regions_leaves_mismatched_or_unclosed_markers() -> None:
    """A mismatched id or a missing end marker leaves the text in place."""
    mismatched = f"<!-- team:a start -->{_SHARED_BLOCK}<!-- team:b end -->"
    unclosed = f"<!-- team:a start -->{_SHARED_BLOCK}"
    assert audit_agents._strip_generated_regions(mismatched) == mismatched
    assert audit_agents._strip_generated_regions(unclosed) == unclosed


def test_strip_generated_regions_pairs_each_start_with_its_own_end() -> None:
    """An unclosed start is skipped; later regions still pair and are removed."""
    text = (
        "keep1 <!-- x:open start --> keep2 "
        "<!-- a:one start --> gone1 <!-- a:one end --> keep3 "
        "<!-- b:two begin --> gone2 <!-- B:TWO end --> keep4"
    )
    out = audit_agents._strip_generated_regions(text)
    assert "gone" not in out
    assert out.split() == [
        "keep1",
        "<!--",
        "x:open",
        "start",
        "-->",
        "keep2",
        "keep3",
        "keep4",
    ]


def test_strip_generated_regions_many_unclosed_starts_is_fast() -> None:
    """8000 unclosed start markers finish well under a second (no rescans)."""
    text = "<!-- team:x start --> word " * 8000
    began = time.perf_counter()
    out = audit_agents._strip_generated_regions(text + "<!-- team:y end -->")
    elapsed = time.perf_counter() - began
    assert out.startswith(text)
    assert elapsed < 1.0


# ---------------------------------------------------------------------------
# Orchestration: run() on a synthetic agents dir
# ---------------------------------------------------------------------------


def test_run_writes_log_and_returns_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """run() always returns 0 and writes ``code_health/audit_agents.log``."""
    (tmp_path / "FOUNDATION.md").write_text("FOUNDATION content for compliance.")
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    (agents_dir / "good.md").write_text(
        "---\n"
        "name: good\n"
        "description: Use proactively when CI fails.\n"
        "tools:\n  - Read\n  - Grep\n"
        "model: haiku\n"
        "---\n\n"
        "# Good\n\nshort body.\n\n"
        "## Workflow\nstep\n\n"
        "## Scope Boundaries\n\n### I WILL\n- x\n\n"
        "## Output\nok\n\n"
        "## Success Criteria\n- pass\n\n"
        "## Output style (always)\nterse\n"
    )
    (agents_dir / "_TEMPLATE.md").write_text("# Template — should be skipped\n")
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    with patch("sys.argv", ["forge-audit-agents"]):
        rc = audit_agents.main()

    assert rc == 0
    log = (code_health_dir(tmp_path) / "audit_agents.log").read_text()
    assert "# forge-audit-agents" in log
    assert "| good" in log
    assert "_TEMPLATE" not in log  # underscore-prefixed files skipped


def test_run_skips_underscore_prefixed_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files starting with ``_`` are not treated as agents."""
    del monkeypatch
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    (agents_dir / "_TEMPLATE.md").write_text("template content")
    (agents_dir / "_DRAFT.md").write_text("draft content")

    paths = audit_agents._iter_agent_files(tmp_path)
    assert paths == []


def test_iter_agent_files_skips_readme_any_case(tmp_path: Path) -> None:
    """A frontmatter-less folder README is not an agent, whatever its case."""
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "README.md").write_text("# Our agents\n")
    (tmp_path / ".claude" / "agents").mkdir(parents=True)
    (tmp_path / ".claude" / "agents" / "readme.md").write_text("# notes\n")
    (tmp_path / ".claude" / "agents" / "real.md").write_text("# Real\n")

    paths = audit_agents._iter_agent_files(tmp_path)

    assert paths == [tmp_path / ".claude" / "agents" / "real.md"]


def test_iter_agent_files_audits_readme_with_frontmatter(tmp_path: Path) -> None:
    """A README opening with `---` frontmatter may load as an agent: audited."""
    (tmp_path / "agents").mkdir()
    readme = tmp_path / "agents" / "README.md"
    readme.write_text("---\nname: readme\n---\n# Agent\n")

    assert audit_agents._iter_agent_files(tmp_path) == [readme]


def test_split_excluded_glob_and_directory_prefix(tmp_path: Path) -> None:
    """Exclude patterns drop matches by glob and by directory prefix."""
    agents_dir = tmp_path / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    for name in ("keep.md", "draft-one.md", "notes.md"):
        (agents_dir / name).write_text("# x\n")
    vendor = tmp_path / "vendor" / "agents"
    vendor.mkdir(parents=True)
    (vendor / "third.md").write_text("# x\n")

    kept, excluded = audit_agents._split_excluded(
        tmp_path,
        audit_agents._iter_agent_files(tmp_path, [agents_dir, vendor]),
        [".claude/agents/draft-*.md", ".claude/agents/notes.md", "vendor"],
    )

    assert kept == [agents_dir / "keep.md"]
    assert excluded == [
        ".claude/agents/draft-one.md",
        ".claude/agents/notes.md",
        "vendor/agents/third.md",
    ]


def test_split_excluded_keeps_files_outside_repo_root(tmp_path: Path) -> None:
    """A path with no repo-relative form cannot match a pattern, so is kept."""
    outside = tmp_path / "elsewhere" / "a.md"
    kept, excluded = audit_agents._split_excluded(
        tmp_path / "repo", [outside], ["elsewhere"]
    )
    assert kept == [outside]
    assert excluded == []


# ---------------------------------------------------------------------------
# _split_generated — ownership-ledger skip of forge-generated copies
# ---------------------------------------------------------------------------


def _write_ledger(repo: Path, entries: list[str]) -> None:
    """Write *entries* as the .claude/.gitignore ledger in *repo*.

    Args:
        repo: Repository root containing the .claude directory.
        entries: Ledger lines to write, one per line.
    """
    claude = repo / ".claude"
    claude.mkdir(exist_ok=True)
    (claude / ".gitignore").write_text("\n".join(entries) + "\n")


def test_split_generated_drops_ledger_listed_agent_copy(tmp_path: Path) -> None:
    """A ledger-listed generated copy is skipped; a tracked consumer file is not."""
    source = tmp_path / "agents" / "foo.md"
    copy = tmp_path / ".claude" / "agents" / "forge-foo.md"
    consumer = tmp_path / ".claude" / "agents" / "consumer.md"
    _write_ledger(tmp_path, ["agents/forge-foo.md"])

    kept, skipped = audit_agents._split_generated(tmp_path, [source, copy, consumer])

    assert kept == [source, consumer]
    assert skipped == [".claude/agents/forge-foo.md"]


def test_split_generated_prefix_matches_skill_dir_entries(tmp_path: Path) -> None:
    """Trailing-slash ledger entries match everything under the generated dir."""
    source = tmp_path / "skills" / "demo" / "SKILL.md"
    copy = tmp_path / ".claude" / "skills" / "forge-demo" / "SKILL.md"
    _write_ledger(tmp_path, ["skills/forge-demo/"])

    kept, skipped = audit_agents._split_generated(tmp_path, [source, copy])

    assert kept == [source]
    assert skipped == [".claude/skills/forge-demo/SKILL.md"]


def test_split_generated_missing_ledger_skips_nothing(tmp_path: Path) -> None:
    """No .claude/.gitignore → fail-open: every discovered file is kept."""
    source = tmp_path / "agents" / "foo.md"
    copy = tmp_path / ".claude" / "agents" / "forge-foo.md"

    kept, skipped = audit_agents._split_generated(tmp_path, [source, copy])

    assert kept == [source, copy]
    assert skipped == []


def test_split_generated_keeps_files_outside_repo_root(tmp_path: Path) -> None:
    """A path with no repo-relative form cannot match a ledger entry, so is kept."""
    outside = tmp_path / "elsewhere" / "a.md"
    _write_ledger(tmp_path, ["agents/forge-a.md"])

    kept, skipped = audit_agents._split_generated(tmp_path / "repo", [outside])

    assert kept == [outside]
    assert skipped == []


def test_split_generated_file_entry_does_not_prefix_match(tmp_path: Path) -> None:
    """A file entry skips exactly itself, never longer names sharing its prefix.

    Only trailing-slash (directory) entries prefix-match.
    """
    copy = tmp_path / ".claude" / "agents" / "forge-foo.md"
    lookalike = tmp_path / ".claude" / "agents" / "forge-foo.md2.md"
    _write_ledger(tmp_path, ["agents/forge-foo.md"])

    kept, skipped = audit_agents._split_generated(tmp_path, [copy, lookalike])

    assert kept == [lookalike]
    assert skipped == [".claude/agents/forge-foo.md"]


def test_split_generated_undecodable_ledger_skips_nothing(tmp_path: Path) -> None:
    """A non-UTF-8 ledger fails open: nothing skipped, no crash."""
    source = tmp_path / "agents" / "foo.md"
    copy = tmp_path / ".claude" / "agents" / "forge-foo.md"
    claude = tmp_path / ".claude"
    claude.mkdir()
    (claude / ".gitignore").write_bytes(b"agents/forge-foo.md\xff\xfe\n")

    kept, skipped = audit_agents._split_generated(tmp_path, [source, copy])

    assert kept == [source, copy]
    assert skipped == []


def test_run_counts_source_once_and_names_generated_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source and its generated copy yield one table row, one word-count finding.

    No self-shared n-gram finding, and the generated copy is named in the log.
    """
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    body = (
        "---\n"
        "name: foo\n"
        "description: Use proactively when foo happens.\n"
        "tools:\n  - Read\n"
        "model: haiku\n"
        "---\n\n"
        "# Foo\n\n" + "word " * 900
    )
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    (agents_dir / "foo.md").write_text(body)
    copy_dir = tmp_path / ".claude" / "agents"
    copy_dir.mkdir(parents=True)
    (copy_dir / "forge-foo.md").write_text(body)
    _write_ledger(tmp_path, ["agents/forge-foo.md"])
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    with patch("sys.argv", ["forge-audit-agents"]):
        assert audit_agents.main() == 0

    log = (code_health_dir(tmp_path) / "audit_agents.log").read_text()
    assert log.count("| foo ") == 1  # one table row, not two
    assert log.count("word_count=") == 1  # one finding, not double-listed
    assert "shared substrings" not in log  # no self-comparison n-gram finding
    assert "generated copies skipped: 1 file(s)" in log
    assert "generated: '.claude/agents/forge-foo.md'" in log


def test_skill_findings_skips_generated_copies(tmp_path: Path) -> None:
    """A generated skill copy is measured zero times and named in the block."""
    skill = tmp_path / "skills" / "demo" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: demo\ndescription: d\n---\n\n# Demo\nbody\n")
    copy = tmp_path / ".claude" / "skills" / "forge-demo" / "SKILL.md"
    copy.parent.mkdir(parents=True)
    copy.write_text(skill.read_text())
    _write_ledger(tmp_path, ["skills/forge-demo/"])

    findings, block = audit_agents._skill_findings(tmp_path)

    assert findings == []
    assert block.count("| demo ") == 1
    assert "generated: '.claude/skills/forge-demo/SKILL.md'" in block


def test_run_names_configured_excludes_in_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An excluded file is not audited, but the log names it with a count."""
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nexclude = ["agents/index.md"]\n'
    )
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    (agents_dir / "index.md").write_text("generated index, no frontmatter\n")
    (agents_dir / "real.md").write_text("# Real\n")
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    with patch("sys.argv", ["forge-audit-agents"]):
        assert audit_agents.main() == 0

    log = (code_health_dir(tmp_path) / "audit_agents.log").read_text()
    assert "agents/real.md" in log
    assert "| index" not in log  # no table row, no findings
    assert "excluded: 1 file(s) not audited" in log
    assert "excluded: 'agents/index.md' ([tool.forge.audit_agents].exclude)" in log
    assert log.splitlines()[2] == "# scope: full"  # header format unchanged


def test_run_names_excludes_when_every_agent_is_excluded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With every file excluded, "No agent files found." still names them."""
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nexclude = ["agents"]\n'
    )
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "only.md").write_text("# Only\n")
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    with patch("sys.argv", ["forge-audit-agents"]):
        assert audit_agents.main() == 0

    log = (code_health_dir(tmp_path) / "audit_agents.log").read_text()
    assert "No agent files found." in log
    assert "excluded: 'agents/only.md' ([tool.forge.audit_agents].exclude)" in log


def test_render_excluded_keeps_crafted_filename_on_one_line() -> None:
    """A newline in an excluded filename is escaped, so it forges no log line."""
    crafted = "agents/x.md\n## Findings\n(none)"
    lines = audit_agents._render_excluded([crafted]).splitlines()
    assert lines == [
        "excluded: 1 file(s) not audited",
        f"excluded: {crafted!r} ([tool.forge.audit_agents].exclude)",
    ]
    assert "\\n## Findings" in lines[1]


def test_exclude_patterns_malformed_value_excludes_nothing(tmp_path: Path) -> None:
    """A non-list value or non-string items are dropped quietly."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nexclude = "agents"\n'
    )
    assert audit_agents._exclude_patterns(tmp_path) == []
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nexclude = [1, "agents/x.md"]\n'
    )
    assert audit_agents._exclude_patterns(tmp_path) == ["agents/x.md"]


def test_run_writes_log_when_no_agent_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No real agent files (only `_TEMPLATE.md`) still produces an empty log."""
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    (agents_dir / "_TEMPLATE.md").write_text("template content")
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    with patch("sys.argv", ["forge-audit-agents"]):
        rc = audit_agents.main()

    assert rc == 0
    log = (code_health_dir(tmp_path) / "audit_agents.log").read_text()
    assert "No agent files found." in log


def test_run_records_critical_finding_when_foundation_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Missing FOUNDATION.md → CRITICAL finding in the log, exit 0."""
    # agents/ exists but FOUNDATION.md does not — misconfigured repo.
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    (agents_dir / "a.md").write_text("# A\n")
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    with patch("sys.argv", ["forge-audit-agents"]):
        rc = audit_agents.main()

    assert rc == 0  # non-blocking
    log = (code_health_dir(tmp_path) / "audit_agents.log").read_text()
    assert "CRITICAL" in log
    assert "FOUNDATION.md not found" in log


# ---------------------------------------------------------------------------
# _iter_agent_files — default-dir union vs explicit --roots scoping
# ---------------------------------------------------------------------------


def test_iter_agent_files_unions_default_dirs(tmp_path: Path) -> None:
    """No explicit roots → both default dirs (agents/, .claude/agents/) scanned."""
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "shipped.md").write_text("# Shipped\n")
    (tmp_path / ".claude" / "agents").mkdir(parents=True)
    (tmp_path / ".claude" / "agents" / "consumer.md").write_text("# Consumer\n")

    paths = audit_agents._iter_agent_files(tmp_path)

    names = {p.name for p in paths}
    assert names == {"shipped.md", "consumer.md"}


def test_iter_agent_files_explicit_roots_scopes_to_given_roots(
    tmp_path: Path,
) -> None:
    """Explicit `roots` restrict the scan to exactly those directories."""
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "shipped.md").write_text("# Shipped\n")
    custom = tmp_path / "custom"
    custom.mkdir()
    (custom / "only.md").write_text("# Only\n")

    paths = audit_agents._iter_agent_files(tmp_path, [custom])

    assert paths == [custom / "only.md"]


def test_iter_agent_files_empty_roots_list_falls_back_to_defaults(
    tmp_path: Path,
) -> None:
    """An empty `roots` list (falsy) falls back to the default dir union."""
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "shipped.md").write_text("# Shipped\n")

    paths = audit_agents._iter_agent_files(tmp_path, [])

    assert paths == [tmp_path / "agents" / "shipped.md"]


# ---------------------------------------------------------------------------
# _effective_reporter_sets — consumer [tool.forge.audit_agents] union
# ---------------------------------------------------------------------------


def test_effective_reporter_sets_unions_consumer_config_onto_shipped(
    tmp_path: Path,
) -> None:
    """A consumer `reporter_agents` list is unioned onto the shipped tuple."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nreporter_agents = ["custom-reporter"]\n'
    )
    reporters, _artifact_reporters = audit_agents._effective_reporter_sets(tmp_path)
    assert reporters == frozenset(audit_agents.REPORTER_AGENT_NAMES) | {
        "custom-reporter"
    }


def test_effective_reporter_sets_unions_artifact_reporters(tmp_path: Path) -> None:
    """A consumer `reporter_with_artifact_agents` list unions onto the shipped set."""
    (tmp_path / "pyproject.toml").write_text(
        "[tool.forge.audit_agents]\n"
        'reporter_with_artifact_agents = ["custom-artifact-reporter"]\n'
    )
    _reporters, artifact_reporters = audit_agents._effective_reporter_sets(tmp_path)
    assert artifact_reporters == frozenset(
        audit_agents._REPORTER_WITH_ARTIFACT_NAMES
    ) | {"custom-artifact-reporter"}


def test_effective_reporter_sets_shipped_name_cannot_gain_artifact_exemption(
    tmp_path: Path,
) -> None:
    """A shipped reporter name in consumer artifact config is ignored.

    The artifact set REMOVES the Write/Edit check, so letting consumer
    config add a shipped reporter (e.g. `design-checker`) would be a
    coverage-shrink vector despite the additive framing. Only genuinely
    new custom names are accepted.
    """
    (tmp_path / "pyproject.toml").write_text(
        "[tool.forge.audit_agents]\n"
        'reporter_with_artifact_agents = ["design-checker", "my-artifact"]\n'
    )
    _reporters, artifact_reporters = audit_agents._effective_reporter_sets(tmp_path)
    assert "my-artifact" in artifact_reporters
    assert artifact_reporters == frozenset(
        audit_agents._REPORTER_WITH_ARTIFACT_NAMES
    ) | {"my-artifact"}
    assert "design-checker" not in artifact_reporters


def test_effective_reporter_sets_non_list_value_degrades_to_shipped_only(
    tmp_path: Path,
) -> None:
    """A non-list `reporter_agents` value (e.g. a bare string) adds nothing."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nreporter_agents = "oops"\n'
    )
    reporters, _artifact_reporters = audit_agents._effective_reporter_sets(tmp_path)
    assert reporters == frozenset(audit_agents.REPORTER_AGENT_NAMES)


def test_effective_reporter_sets_non_string_items_dropped(tmp_path: Path) -> None:
    """Non-string items in the consumer list are dropped, strings kept."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.audit_agents]\nreporter_agents = [1, 2, "valid-name"]\n'
    )
    reporters, _artifact_reporters = audit_agents._effective_reporter_sets(tmp_path)
    assert reporters == frozenset(audit_agents.REPORTER_AGENT_NAMES) | {"valid-name"}


def test_effective_reporter_sets_missing_config_returns_shipped_defaults(
    tmp_path: Path,
) -> None:
    """No `[tool.forge.audit_agents]` section → exactly the shipped defaults."""
    reporters, artifact_reporters = audit_agents._effective_reporter_sets(tmp_path)
    assert reporters == frozenset(audit_agents.REPORTER_AGENT_NAMES)
    assert artifact_reporters == frozenset(audit_agents._REPORTER_WITH_ARTIFACT_NAMES)


# ---------------------------------------------------------------------------
# run() roots param — default union vs explicit scoping
# ---------------------------------------------------------------------------


def test_run_roots_param_empty_scans_default_union(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`run(scope, [], config)` scans the default agents/ + .claude/agents/ union."""
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "shipped.md").write_text("# Shipped\n\n## Workflow\nx\n")
    (tmp_path / ".claude" / "agents").mkdir(parents=True)
    (tmp_path / ".claude" / "agents" / "consumer.md").write_text(
        "# Consumer\n\n## Workflow\nx\n"
    )
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    rc = audit_agents.run(
        audit_agents.Scope.FULL,
        [],
        audit_agents.AgentsConfig(output=tmp_path / "log.log"),
    )

    assert rc == 0
    log = (tmp_path / "log.log").read_text()
    assert "| shipped" in log
    assert "| consumer" in log


def test_run_roots_param_explicit_scopes_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`run(scope, [custom], config)` scans only the explicit root."""
    (tmp_path / "FOUNDATION.md").write_text("Foundation text.")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "shipped.md").write_text("# Shipped\n\n## Workflow\nx\n")
    custom = tmp_path / "custom"
    custom.mkdir()
    (custom / "only.md").write_text("# Only\n\n## Workflow\nx\n")
    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.audit.common.repo_root", lambda: tmp_path)

    rc = audit_agents.run(
        audit_agents.Scope.FULL,
        [custom],
        audit_agents.AgentsConfig(output=tmp_path / "log.log"),
    )

    assert rc == 0
    log = (tmp_path / "log.log").read_text()
    assert "| only" in log
    assert "| shipped" not in log


# ---------------------------------------------------------------------------
# main() --roots argument resolution
# ---------------------------------------------------------------------------


def test_main_resolves_roots_arg_dropping_nonexistent_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`main()` resolves `--roots` to absolute paths, dropping nonexistent dirs.

    SCENARIO: a consumer passes `--roots` naming one real and one
        missing directory; only the real one reaches `run()`.
    MOCK SETUP: `audit_agents.run` is patched to a recorder capturing its
        `roots` argument instead of doing a real scan; `repo_root` is
        patched to `tmp_path`. `sys.argv` requests both an existing
        (`keepme`) and a nonexistent (`missing`) directory.
    EXPECTED BEHAVIOR: the recorded `roots` list contains only the
        resolved absolute path to `keepme`.
    """
    (tmp_path / "keepme").mkdir()
    recorded: dict[str, object] = {}

    def _fake_run(scope: object, roots: list[Path], config: object) -> int:
        recorded["roots"] = roots
        return 0

    monkeypatch.setattr("forge.audit.agents.repo_root", lambda: tmp_path)
    monkeypatch.setattr(audit_agents, "run", _fake_run)

    with patch("sys.argv", ["forge-audit-agents", "--roots", "keepme", "missing"]):
        rc = audit_agents.main()

    assert rc == 0
    assert recorded["roots"] == [(tmp_path / "keepme").resolve()]
