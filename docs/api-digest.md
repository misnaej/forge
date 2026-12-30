# API Digest

A compact index of this codebase's symbols — every top-level function and class, with its signature and one-line summary. Both public API and internal helpers are indexed; internal helpers are tagged _(internal)_. Use it to check whether a helper for a task already exists before writing a new one (DRY) — reuse candidates are often private.

> **Generated file — do not edit by hand.** Regenerate with `forge-gen-api-digest`; check for drift with `forge-gen-api-digest --check`.

## `forge`

> _Forge: shared engineering foundation._


## `forge._hook_helpers`

> _Shared helpers for forge's managed git-hook entrypoints._

- `run_foundation_drift_check(hook_name: str) -> int` — Run ``install-forge-claude-md --check --quiet``.
- `run_vibe_regen(hook_name: str) -> None` — Regenerate the Vibe instruction surface when the repo opted in.
- `run_hook_extensions(hook_name: str) -> None` — Run consumer extension scripts under ``.githooks/<hook_name>.d/``.
- `run_claude_integration(hook_name: str) -> None` — Regenerate the Claude Code integration for this checkout.

## `forge.agent_harness`

> _Frozen harness profiles for agent runtime adapters._

- `class HarnessName` — Enumeration of supported agent harnesses.
- `class VerdictEmitter` — Pure function emitter for harness-specific verdicts.
- `match_is_marker(match: re.Match[str]) -> bool` — Return whether a :data:`PLUGIN_REFERENCE_RE` match is a block marker.
- `class HarnessProfile` — Frozen profile for a single agent harness.
- `_emit_claude_deny(_reason: str) -> tuple[int, str]` _(internal)_ — Emit a Claude Code deny verdict.
- `_emit_claude_pass() -> tuple[int, str]` _(internal)_ — Emit a Claude Code pass verdict.
- `_emit_claude_error(reason: str) -> tuple[int, str]` _(internal)_ — Emit a Claude Code error verdict.
- `_emit_vibe_deny(reason: str) -> tuple[int, str]` _(internal)_ — Emit a Vibe deny verdict.
- `_emit_vibe_pass() -> tuple[int, str]` _(internal)_ — Emit a Vibe pass verdict.
- `_emit_vibe_error(reason: str) -> tuple[int, str]` _(internal)_ — Emit a Vibe error verdict.
- `get_harness_profile(name: str) -> HarnessProfile` — Retrieve a harness profile by name.
- `get_all_harness_names() -> list[str]` — Return the list of all known harness names.
- `emit_block(reason: str, harness_name: str) -> tuple[int, str]` — Emit a block verdict for the specified harness.
- `emit_pass(harness_name: str) -> tuple[int, str]` — Emit a pass verdict for the specified harness.
- `emit_error(reason: str, harness_name: str) -> tuple[int, str]` — Emit an error verdict for the specified harness.
- `translate_event(vibe_event: str, harness_name: str) -> str | None` — Translate a Vibe event name to the corresponding Claude event name.
- `translate_tool_matcher(harness_matcher: str, harness_name: str) -> str | None` — Translate a harness-specific tool matcher to Claude matcher.
- `translate_tool_name(engine_tool: str, harness_name: str) -> str` — Translate an engine tool name to the harness's tool name.
- `translate_payload_field(field_name: str, harness_name: str) -> str | None` — Translate a payload field name from harness format to Claude format.
- `resolve_hooks_base() -> Path` — Return the directory guard scripts live in for this checkout.
- `map_plugin_references(text: str, *, harness: str, names: Iterable[str] | None = None) -> str` — Rewrite canonical agent and skill references into *harness*'s namespace.

## `forge.agent_profile`

> _forge-agent-profile — where the agents' time goes, and what they wrote._

- `_subagent_transcript_name(agent_id: str) -> str` _(internal)_ — Return the transcript file name for *agent_id*.
- `_agent_id_from_transcript(path: Path) -> str | None` _(internal)_ — Return the agent id a subagent transcript path names, if it is one.
- `_resolve_subagent_transcript(path: str | None, *, session_id: str | None, agent_id: str) -> Path | None` _(internal)_ — The transcript belonging to *agent_id*, or ``None`` when none is readable.
- `_is_path_component(value: str | None) -> TypeGuard[str]` _(internal)_ — Whether *value* is safe to splice into a path as one segment.
- `default_transcripts_dir(root: Path) -> Path | None` — Claude Code's transcript directory for the checkout at *root*.
- `_projects_dir() -> Path` _(internal)_ — Claude Code's per-user directory of project transcript directories.
- `_transcript_cwd(project: Path) -> Path | None` _(internal)_ — The checkout a transcript directory's sessions ran in.
- `repo_transcript_dirs(root: Path, projects: Path | None = None) -> list[Path]` — Every transcript directory belonging to a checkout of *root*'s repo.
- `_read_meta(transcript: Path) -> dict[str, Any]` _(internal)_ — The ``agent-<id>.meta.json`` sidecar Claude Code writes beside a transcript.
- `class TranscriptStats` — What a subagent transcript adds to a run's ledger record.
- `class AgentRun` — One agent invocation, assembled from the ledger and its transcript.
  - `wall_s(self) -> float` — Seconds from first to last known record, or ``0`` when unbounded.
  - `active_s(self) -> float` — Wall time with every gap longer than :data:`IDLE_GAP_S` clipped.
  - `loop_suspect(self) -> bool` — True when one identical tool call recurs past the threshold.
  - `precommit_runs(self) -> int` — Full ``forge-precommit`` runs: the ledger's count, or the transcript's.
  - `cap_breach(self) -> bool` — True for a precommit-fixer run past its full-run cap.
- `class TypeRow` — Per-agent-type aggregate for the report table.
- `class ToolRow` — Per-tool aggregate from ``PostToolUse`` durations.
- `_iter_jsonl(path: Path) -> Iterator[dict[str, Any]]` _(internal)_ — Yield the JSON objects in *path*, skipping lines that are not one.
- `class EditReceipt` — Which working-tree files a subagent wrote, rather than the caller.
- `subagent_edits(root: Path, *, since: datetime | None = None, session_id: str | None = None, paths: Iterable[str] | None = None) -> EditReceipt` — Read the hook ledger for files a subagent wrote.
- `_safe_label(raw: str) -> str` _(internal)_ — Render an untrusted path as one bounded, single-line label.
- `_relative_to_root(raw: str, root: Path) -> str` _(internal)_ — Return *raw* relative to *root*, marked when it is not under it.
- `render_edit_receipt(receipt: EditReceipt) -> str` — Render the receipt as the line an agent hands back.
- `_event_ts(event: dict[str, Any]) -> datetime | None` _(internal)_ — A ledger event's timestamp, preferring the millisecond field.
- `_clipped_gap(previous: datetime | None, current: datetime) -> float` _(internal)_ — Seconds between two records, clipped at :data:`IDLE_GAP_S`.
- `active_and_wall(timestamps: Iterable[datetime]) -> tuple[float, float]` — Active and wall seconds spanned by a set of record times.
- `_run_key(event: dict[str, Any]) -> tuple[str, str]` _(internal)_ — ``(agent_id, agent_type)`` for an event; main-session tools get a pseudo id.
- `_apply_event(runs: dict[str, AgentRun], event: dict[str, Any]) -> None` _(internal)_ — Fold one ledger event into *runs*.
- `_apply_tool_event(run: AgentRun, event: dict[str, Any]) -> None` _(internal)_ — Accumulate one ``PostToolUse`` event's duration into *run*.
- `runs_from_ledger(events: Iterable[dict[str, Any]]) -> dict[str, AgentRun]` — Pair ledger events into runs keyed by agent id.
- `tool_rows(events: Iterable[dict[str, Any]]) -> list[ToolRow]` — Aggregate ``PostToolUse`` durations per tool name, costliest first.
- `_content_blocks(record: dict[str, Any]) -> list[dict[str, Any]]` _(internal)_ — The content blocks of a transcript record's message, if it has any.
- `_is_resume(record: dict[str, Any]) -> bool` _(internal)_ — True for a user record carrying a new prompt rather than tool results.
- `_call_signature(block: dict[str, Any]) -> str` _(internal)_ — Identity of a tool call: its name plus its canonicalised input.
- `_describe_call(block: dict[str, Any]) -> str` _(internal)_ — Human label for a tool call, trimmed for a report line.
- `_call_label(text: str) -> str` _(internal)_ — Flatten *text* to printable characters and cap it at the label width.
- `parse_transcript(path: Path) -> TranscriptStats | None` — Extract timing and loop signals from one subagent transcript.
- `class _TranscriptScan` _(internal)_ — Running state of one :func:`parse_transcript` pass.
  - `new_segment(self, stats: TranscriptStats) -> None` — Close a prompt segment: keep its precommit count, reset repeats.
  - `assistant(self, stats: TranscriptStats, record: dict[str, Any]) -> None` — Fold one assistant record: its request (once) and its tool calls.
  - `results(self, stats: TranscriptStats, record: dict[str, Any]) -> None` — Measure the tool results a user record returns to the agent.
  - `finish(self, stats: TranscriptStats) -> None` — Copy the scan's totals into *stats*.
- `_is_full_precommit_run(block: dict[str, Any]) -> int` _(internal)_ — ``1`` when a ``Bash`` tool call runs ``forge-precommit`` without ``--only``.
- `_agent_types_from_sessions(root: Path) -> dict[str, tuple[str, str | None]]` _(internal)_ — Map subagent ids to ``(agent_type, description)`` from main-session transcripts.
- `runs_from_transcripts(root: Path) -> dict[str, AgentRun]` — Build runs from every subagent transcript under *root*.
- `class TranscriptFilter` — Which transcript files a per-branch scan may skip unparsed.
  - `wants(self, path: Path) -> bool` — Whether *path* can hold a record this scan counts.
- `branch_usage(dirs: Iterable[Path], keep: TranscriptFilter | None = None) -> BranchUsageTally` — Token usage and activity per branch across the transcripts in *dirs*.
- `_digest_record(run: AgentRun, stats: TranscriptStats) -> dict[str, object]` _(internal)_ — One digest line for *run*: its ids, its transcript stats, and when.
- `_is_count(value: object) -> bool` _(internal)_ — Whether *value* is a JSON integer (``bool`` excluded).
- `_is_size(value: object) -> bool` _(internal)_ — Whether *value* is a non-negative JSON integer — a token or char count.
- `_stats_from_digest(record: dict[str, Any]) -> TranscriptStats | None` _(internal)_ — Rebuild the stats one digest line carries, ``None`` when it is damaged.
- `_token_fields_from_digest(record: dict[str, Any]) -> dict[str, Any] | None` _(internal)_ — The token fields a digest line carries; lines from before them load bare.
- `_load_digest(path: Path) -> dict[str, TranscriptStats]` _(internal)_ — Read the transcript digest: the last good line per agent id wins.
- `_digest_is_behind(stats: TranscriptStats, known: TranscriptStats | None) -> bool` _(internal)_ — Whether *stats* says more than the digest already holds for its run.
- `_record_digest(path: Path, runs: Iterable[AgentRun], digest: dict[str, TranscriptStats]) -> None` _(internal)_ — Append a digest line for every run whose stats are new or have grown.
- `collect_runs(ledger_path: Path, transcripts_root: Path | None, *, record_digest: bool = True, root: Path | None = None, vibe_sessions_dir: Path | None = None) -> list[AgentRun]` — Assemble every known run: ledger first, other sources as backfill.
- `_attach_transcripts(runs: dict[str, AgentRun]) -> None` _(internal)_ — Fill each ledger run's stats from its transcript when it resolves.
- `merge_transcript_runs(runs: dict[str, AgentRun], transcripts_root: Path | None) -> None` — Backfill runs from a scanned Claude transcripts directory.
- `merge_vibe_runs(runs: dict[str, AgentRun], root: Path, sessions_dir: Path | None) -> None` — Merge Vibe subagent sessions that no ledger run covers.
- `_vibe_run_to_agent_run(key: str, vibe_run: VibeRun) -> AgentRun` _(internal)_ — Convert one Vibe run into an :class:`AgentRun`.
- `_start_of(run: AgentRun) -> datetime` _(internal)_ — A run's best-known start, for ordering (unknown sorts first).
- `filter_runs(runs: list[AgentRun], *, agent_type: str | None = None, since: datetime | None = None, last: int | None = None) -> list[AgentRun]` — Narrow *runs* by type, start time, and recency.
- `type_rows(runs: Iterable[AgentRun]) -> list[TypeRow]` — Aggregate wall time per agent type, costliest total first.
- `_fmt_s(seconds: float) -> str` _(internal)_ — Compact duration: ``42s``, ``3m10s``, ``2h05m``.
- `_run_label(run: AgentRun) -> str` _(internal)_ — One report line's identity for a run: type + description or id.
- `render_report(runs: list[AgentRun], tools: list[ToolRow], *, top: int) -> str` — Render the human report.
- `_render_type_table(runs: list[AgentRun]) -> list[str]` _(internal)_ — Per-type table plus the wall/active totals line.
- `_render_slowest(runs: list[AgentRun], top: int) -> list[str]` _(internal)_ — The *top* slowest runs by wall time.
- `_render_tools(tools: list[ToolRow]) -> list[str]` _(internal)_ — Per-tool cost table (ledger ``PostToolUse`` durations only).
- `_render_suspects(runs: list[AgentRun]) -> list[str]` _(internal)_ — Loop suspects and precommit-fixer cap breaches.
- `_iso(value: object) -> str | None` _(internal)_ — ISO-8601 text for a datetime, ``None`` for anything else.
- `_run_json(run: AgentRun) -> dict[str, Any]` _(internal)_ — JSON-safe view of a run (datetimes as ISO strings, properties included).
- `render_json(runs: list[AgentRun], tools: list[ToolRow]) -> str` — Machine-readable report: runs, per-type rows, per-tool rows.
- `waste_flags(run: AgentRun) -> list[WasteFlag]` — The mechanical waste findings for *run* (none without token data).
- `load_sessions(transcripts: Path | None, runs: Iterable[AgentRun], *, root: Path | None = None, vibe_sessions_dir: Path | None = None) -> dict[str, SessionTokens]` — Parse the main sessions of the report's window, on either harness.
- `join_sessions(runs: Iterable[AgentRun], sessions: dict[str, SessionTokens]) -> None` — Link each subagent run to the skill and brief that launched it.
- `_grouped(rows: Iterable[tuple[str, TokenUsage, int]]) -> list[TokenRow]` _(internal)_ — Sum usage and report size per label, ranked.
- `render_tokens(runs: list[AgentRun], sessions: dict[str, SessionTokens]) -> str` — Render the ``--tokens`` report for *runs* and their sessions.
- `append_history(root: Path, runs: list[AgentRun], label: str) -> None` — Append one summary line for this report to the profile ledger.
- `_render_history(root: Path) -> int` _(internal)_ — Print the append-only profile ledger as a trend table.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — The CLI surface.
- `_render_edits(root: Path, *, session_id: str | None = None) -> int` _(internal)_ — Print the subagent-edit receipt for the uncommitted change set.
- `main() -> int` — Entry point for ``forge-agent-profile``.

## `forge.agent_profile_tokens`

> _Token accounting for ``forge-agent-profile --tokens``._

- `class TokenUsage` — Summed request usage for one run, skill, or agent type.
  - `prompt_tokens(self) -> int` — Tokens sent to the model across all requests.
  - `total_tokens(self) -> int` — Prompt plus output tokens.
  - `new_tokens(self) -> int` — Tokens not served from cache: fresh input, cache writes, output.
  - `fixed_cost(self) -> int` — Prompt tokens spent re-sending the fixed context, every request.
  - `fixed_share(self) -> float` — :attr:`fixed_cost` as a share of prompt tokens (``0`` when none).
  - `add(self, other: TokenUsage) -> None` — Add *other*'s counts into this usage.
- `printable(text: str) -> str` — *text* with every non-printable character turned into a space.
- `nonneg_int(value: object) -> int` — A usage field as a non-negative int (``0`` for anything else).
- `class UsageTally` — Adds each request's usage once, however many records repeat it.
  - `add_record(self, record: dict[str, Any]) -> bool` — Count *record*'s usage unless its message was already counted.
- `tool_result_chars(block: dict[str, Any]) -> int` — Characters a ``tool_result`` block puts back into the conversation.
- `_record_text(record: dict[str, Any]) -> str` _(internal)_ — The plain text a user record carries, for hand-back detection.
- `class SessionTokens` — What one main-session transcript says about tokens and delegations.
  - `usage(self) -> TokenUsage` — All skills' usage summed.
- `parse_session(records: Iterable[dict[str, Any]]) -> SessionTokens` — Split a main-session transcript's tokens by the skill that was active.
- `_note_delegations(session: SessionTokens, record: dict[str, Any], skill: str) -> None` _(internal)_ — Record each delegation an assistant record makes.
- `_note_handback(session: SessionTokens, record: dict[str, Any]) -> None` _(internal)_ — Record a subagent hand-back delivered into the conversation.
- `class BranchEvent` — One transcript record on a branch: when, who, and what it cost.
- `class BranchSummary` — A branch's events inside one time window, summed.
- `_bash_counts(record: dict[str, Any]) -> tuple[int, int]` _(internal)_ — ``(precommit, smart-test)`` ``Bash`` calls an assistant record makes.
- `_model(record: dict[str, Any]) -> str | None` _(internal)_ — The model an assistant record names; ``None`` for synthetic or absent.
- `_in_window(time: datetime | None, after: datetime | None, until: datetime | None) -> bool` _(internal)_ — Whether *time* falls in ``after < time <= until``.
- `class BranchUsageTally` — Every transcript record per git branch, for windowed per-PR sums.
  - `add_transcript(self, records: Iterable[dict[str, Any]], agent_type: str, run: str) -> None` — Keep one transcript's records under the branches they ran on.
  - `branches_with_usage(self) -> set[str]` — Branches with at least one request.
  - `summary(self, branch: str, *, after: datetime | None = None, until: datetime | None = None) -> BranchSummary | None` — Sum *branch*'s events with ``after < time <= until``.
  - `daily(self, branch: str) -> dict[tuple[str, str], TokenUsage]` — *branch*'s usage per ``(UTC day, agent type)``.
- `parse_ts(value: object) -> datetime | None` — A transcript ``timestamp`` as an aware UTC datetime, ``None`` if absent.
- `class TokenRow` — One ranked line: an agent type or a skill, and what it cost.
- `class WasteFlag` — One mechanical waste finding, with the tokens it concerns.
- `rank(rows: Iterable[TokenRow]) -> list[TokenRow]` — Order rows by total tokens, costliest first.
- `fmt_tokens(count: int) -> str` — Compact token count: ``950``, ``42k``, ``3.1M``.
- `_table(title: str, rows: list[TokenRow]) -> list[str]` _(internal)_ — A ranked token table.
- `class TokenReport` — Everything the ``--tokens`` view shows, already ranked.
- `render_token_report(report: TokenReport) -> str` — Render the ``--tokens`` report.

## `forge.audit`

> _Forge audit pack: deterministic scripts that surface design issues._


## `forge.audit.agents`

> _forge-audit-agents — measure agents against the canonical template._

- `class AgentDoc` — Parsed view of one ``agents/*.md`` file.
- `_split_frontmatter(text: str) -> tuple[dict[str, str | tuple[str, ...]], str]` _(internal)_ — Split YAML-ish frontmatter from the rest of an agent file.
- `_parse_agent(path: Path, repo_root_path: Path) -> AgentDoc` _(internal)_ — Read and parse one agent file.
- `_check_word_count(agent: AgentDoc) -> list[Finding]` _(internal)_ — Flag agent bodies above the length budget.
- `_check_frontmatter(agent: AgentDoc) -> list[Finding]` _(internal)_ — Flag missing required frontmatter keys.
- `_check_description_shape(agent: AgentDoc) -> list[Finding]` _(internal)_ — Flag descriptions that read as role labels rather than routing triggers.
- `_sanitize_fragment(text: str, limit: int = 40) -> str` _(internal)_ — Return consumer-authored *text* made safe for a code_health log line.
- `_is_reporter_agent(agent: AgentDoc, reporters: frozenset[str]) -> bool` _(internal)_ — Return True when *agent* is in the effective reporter set.
- `_check_reporter_tools(agent: AgentDoc, reporters: frozenset[str], artifact_reporters: frozenset[str]) -> list[Finding]` _(internal)_ — Flag reporter agents holding mutating tools (`Write`/`Edit`).
- `_check_reporter_verified_at(agent: AgentDoc, reporters: frozenset[str]) -> list[Finding]` _(internal)_ — Flag reporter agents missing the ``verified-at:`` header instruction.
- `_check_header_contract(agent: AgentDoc, names: frozenset[str], *, header: str, rationale: str) -> list[Finding]` _(internal)_ — Flag an agent in *names* whose body never mentions *header*.
- `_check_required_sections(agent: AgentDoc) -> list[Finding]` _(internal)_ — Flag missing canonical H2 sections.
- `_check_section_order(agent: AgentDoc) -> list[Finding]` _(internal)_ — Flag required H2 sections appearing out of template order.
- `_check_delegation_markers(agent: AgentDoc, known_agents: frozenset[str]) -> list[Finding]` _(internal)_ — Flag ``forge:`` markers naming agents that do not exist.
- `_tokens(text: str) -> list[str]` _(internal)_ — Return whitespace-split lowercase tokens of *text*.
- `_ngrams(tokens: list[str], n: int) -> set[str]` _(internal)_ — Return the set of *n*-token windows from *tokens*.
- `_check_foundation_restatements(agent: AgentDoc, foundation_ngrams: set[str]) -> list[Finding]` _(internal)_ — Flag substrings of ``SHARED_TOKEN_MIN`` tokens shared with FOUNDATION.
- `_strip_generated_regions(text: str) -> str` _(internal)_ — Remove complete generated-block regions (markers included) from *text*.
- `_cross_agent_duplicate_findings(agents: list[AgentDoc]) -> list[Finding]` _(internal)_ — Flag n-grams that appear in two or more agent files.
- `class AgentsConfig` — Configuration for ``forge-audit-agents``.
- `_iter_agent_files(repo_root_path: Path, roots: list[Path] | None = None) -> list[Path]` _(internal)_ — Return every public agent markdown file under the scan roots.
- `_split_excluded(repo_root_path: Path, paths: list[Path], exclude: list[str]) -> tuple[list[Path], list[str]]` _(internal)_ — Separate the agent files an *exclude* pattern drops from those kept.
- `_render_excluded(excluded: list[str]) -> str` _(internal)_ — Render the excluded-files block appended to the log summary.
- `_split_generated(repo_root_path: Path, paths: list[Path]) -> tuple[list[Path], list[str]]` _(internal)_ — Drop forge-generated copies of already-scanned sources from *paths*.
- `_render_generated(skipped: list[str]) -> str` _(internal)_ — Render the generated-copy block appended to the log summary.
- `_exclude_patterns(repo_root_path: Path) -> list[str]` _(internal)_ — Return the ``[tool.forge.audit_agents].exclude`` patterns.
- `_effective_reporter_sets(repo_root_path: Path) -> tuple[frozenset[str], frozenset[str]]` _(internal)_ — Return the effective reporter / reporter-with-artifact name sets.
- `_per_agent_findings(agent: AgentDoc, foundation_ngrams: set[str], reporters: frozenset[str], artifact_reporters: frozenset[str], known_agents: frozenset[str] | None = None) -> list[Finding]` _(internal)_ — Run every per-agent check and return the combined finding list.
- `_iter_skill_files(root: Path) -> list[Path]` _(internal)_ — Return every skill instruction file to measure, repo-relative order.
- `_check_skill_word_count(path: str, body: str) -> list[Finding]` _(internal)_ — Flag a skill whose instruction text runs past the length budget.
- `_skill_findings(root: Path) -> tuple[list[Finding], str]` _(internal)_ — Measure every skill file and render its summary block.
- `_render_summary(agents: list[AgentDoc], findings: list[Finding]) -> str` _(internal)_ — Render the per-agent summary table for the log header.
- `word_cap_findings(root: Path) -> list[Finding]` — Return the HARD word-cap findings over every agent and skill file.
- `delegation_marker_findings(root: Path, paths: list[Path]) -> list[Finding]` — Return delegation-marker findings for the given agent files only.
- `run(scope: Scope, roots: list[Path], config: AgentsConfig) -> int` — Walk every agent file and emit findings to ``code_health/audit_agents.log``.
- `main() -> int` — CLI entry point for ``forge-audit-agents``.

## `forge.audit.all`

> _Orchestrator: run every forge-audit-* script and write a summary log._

- `class SubResult` — Outcome of running one sub-audit.
- `_run_one(name: str, scope: str, roots: list[str] | None) -> SubResult` _(internal)_ — Invoke a sub-audit CLI and parse its log.
- `_render_summary(results: list[SubResult]) -> str` _(internal)_ — Render the aggregate summary log text.
- `main() -> int` — Run every sub-audit and write ``code_health/audit_summary.log``.

## `forge.audit.claims`

> _forge-audit-claims: extract domain claims from docstrings/comments._

- `class ClaimsConfig` — Tunable knobs for the claims audit.
- `_is_suppression_comment(line_text: str) -> bool` _(internal)_ — Return ``True`` if a comment is a known lint/type-checker directive.
- `_looks_like_claim(text: str) -> bool` _(internal)_ — Return ``True`` if ``text`` matches any of the claim patterns.
- `_matched_terms(text: str, lexicon: frozenset[str]) -> list[str]` _(internal)_ — Return the lexicon terms that appear in ``text`` (case-insensitive).
- `_docstring_findings(source_lines: list[str], docstring: str, docstring_lineno: int, rel: str, lexicon: frozenset[str]) -> list[Finding]` _(internal)_ — Build claim findings from one docstring.
- `_locate_claim_line(source_lines: list[str], start_line: int, claim_text: str, *, fallback_offset: int) -> int` _(internal)_ — Find the absolute line number containing ``claim_text``.
- `_docstring_node_findings(tree: ast.Module, source_lines: list[str], rel: str, lexicon: frozenset[str]) -> list[Finding]` _(internal)_ — Scan every module / class / function docstring in a tree.
- `_comment_findings(text: str, source_lines: list[str], rel: str, lexicon: frozenset[str]) -> list[Finding]` _(internal)_ — Scan every inline ``#`` comment for claims.
- `_scan_file(path: Path, lexicon: frozenset[str]) -> list[Finding]` _(internal)_ — Scan a single ``.py`` file for claim candidates.
- `load_repo_lexicon(*, use_default: bool = True) -> frozenset[str]` — Read ``forge-audit-claims.toml`` (if present) and merge with default.
- `run(scope: Scope, roots: list[Path], config: ClaimsConfig) -> int` — Execute the claims-extraction pipeline.
- `main() -> int` — CLI entry point for ``forge-audit-claims``.

## `forge.audit.common`

> _Shared helpers for the forge-audit-* CLI scripts._

- `class Scope` — Audit scope selector.
- `class Severity` — Finding severity tier.
- `sanitize_log_text(text: str) -> str` — Escape non-printable characters so a value cannot forge log lines.
- `class Finding` — One audit observation with provenance.
  - `render(self) -> str` — Render this finding as a single block in the log file.
- `strip_code_blocks(body: str) -> str` — Remove fenced code blocks (``` ... ```) from *body*.
- `instruction_word_count(body: str) -> int` — Return the measured length of always-loaded instruction text.
- `under_module_prefix(module: str, prefix: str) -> bool` — Return whether *module* equals *prefix* or is a dotted child of it.
- `make_audit_parser(prog: str, description: str, *, honours_scope: bool = True) -> argparse.ArgumentParser` — Build the shared CLI surface for an audit script.
- `resolve_roots(roots: list[str] | None) -> list[Path]` — Resolve the effective scan roots.
- `_is_excluded(path: Path) -> bool` _(internal)_ — Return ``True`` if ``path`` lies under any default-excluded directory.
- `iter_files(scope: Scope, roots: list[Path], *, suffix: str = '.py') -> Iterator[Path]` — Yield matching files under ``roots`` respecting ``scope``.
- `select_like_audit(root: Path, rels: list[str], *, suffix: str | tuple[str, ...] = '.py', roots: list[Path] | None = None) -> list[str]` — Keep the *rels* an audit's file selection would include.
- `untracked_summary_line(scope: Scope, *, suffix: str | tuple[str, ...] = '.py', roots: list[Path] | None = None, root: Path | None = None) -> str` — Return the note naming untracked files a changed-files run left out.
- `relpath(path: Path) -> str` — Render ``path`` relative to the repo root for log stability.
- `read_finding_count(log_text: str) -> int` — Return the ``# findings: N`` count :func:`write_log` puts in a log header.
- `read_scope(log_text: str) -> str | None` — Return the ``# scope:`` value :func:`write_log` puts in a log header.
- `write_log(name: str, findings: Iterable[Finding], summary: str, *, output: Path | None = None, scope: Scope | None = None) -> Path` — Write findings + summary to ``code_health/audit_<name>.log``.
- `exit_code_for(findings: Iterable[Finding]) -> int` — Map findings to a process exit code.
- `count_by_severity(findings: Iterable[Finding]) -> dict[Severity, int]` — Tally findings per severity tier.

## `forge.audit.data`

> _forge-audit-data: structured-data integrity checks._

- `class DataConfig` — Tunable knobs for the data audit.
- `_gather_files(scope: Scope, roots: list[Path], suffixes: tuple[str, ...]) -> list[Path]` _(internal)_ — Collect candidate data files across the configured suffixes.
- `_check_csv(path: Path) -> list[Finding]` _(internal)_ — Verify CSV column count is consistent across every row.
- `_check_json(path: Path) -> list[Finding]` _(internal)_ — Parse a JSON file; report any decode error.
- `_check_jsonschema(path: Path, data: object) -> list[Finding]` _(internal)_ — Validate a parsed JSON document against ``<path>.schema.json`` if present.
- `_check_toml(path: Path) -> list[Finding]` _(internal)_ — Parse a TOML file; report any decode error.
- `_check_yaml(path: Path) -> list[Finding]` _(internal)_ — Parse a YAML file; report any decode error.
- `_check_one(path: Path) -> list[Finding]` _(internal)_ — Dispatch a single file to the appropriate parser.
- `run(scope: Scope, roots: list[Path], config: DataConfig) -> int` — Execute the data-integrity audit.
- `main() -> int` — CLI entry point for ``forge-audit-data``.

## `forge.audit.deps`

> _forge-audit-deps: module dependency analysis._

- `class ModuleNode` — One Python module after parsing.
- `class DepsConfig` — Tunable knobs for the dependency-analysis pipeline.
- `_abstractness(tree: ast.Module) -> tuple[int, int]` _(internal)_ — Count abstract vs total class definitions in a module.
- `class _TarjanState` _(internal)_ — Mutable scratch space shared across Tarjan recursion frames.
- `_pop_scc(state: _TarjanState, root: str) -> None` _(internal)_ — Pop nodes off the DFS stack down to ``root``, forming one SCC.
- `_strongconnect(node: str, graph: dict[str, set[str]], state: _TarjanState) -> None` _(internal)_ — Tarjan inner step rooted at ``node``.
- `_tarjan_scc(graph: dict[str, set[str]]) -> list[list[str]]` _(internal)_ — Compute strongly-connected components via Tarjan's algorithm.
- `_compute_couplings(graph: dict[str, set[str]]) -> tuple[dict[str, int], dict[str, int]]` _(internal)_ — Compute afferent and efferent coupling counts.
- `_instability(ca: int, ce: int) -> float` _(internal)_ — Compute the Martin instability metric.
- `_build_cycle_findings(sccs: list[list[str]], modules: dict[str, ModuleNode]) -> list[Finding]` _(internal)_ — Render multi-node SCCs as CRITICAL ADP-violation findings.
- `_build_distance_findings(modules: dict[str, ModuleNode], ca: dict[str, int], ce: dict[str, int], *, threshold: float) -> list[Finding]` _(internal)_ — Render main-sequence-distance violations as LOW findings.
- `_run_tach() -> list[Finding]` _(internal)_ — Run optional ``tach check`` and translate violations to findings.
- `_scan_module(path: Path, package_roots: list[Path]) -> tuple[str, ModuleNode, set[str], set[str]] | None` _(internal)_ — Parse a single file into (name, node, design-imports, runtime-imports).
- `_build_internal_graph(modules: dict[str, ModuleNode], raw_imports: dict[str, set[str]]) -> dict[str, set[str]]` _(internal)_ — Project raw imports onto the known-module graph.
- `render_dependency_tree(graph: dict[str, set[str]], sccs: list[list[str]]) -> str` — Render the internal dependency graph as a readable plain-text tree.
- `_write_tree_log(tree: str, *, output: Path | None) -> Path` _(internal)_ — Write the rendered dependency tree to ``code_health/audit_deps_tree.log``.
- `build_module_graphs(scope: Scope, roots: list[Path]) -> tuple[dict[str, ModuleNode], dict[str, set[str]], dict[str, set[str]]]` — Scan source roots once and project both import views.
- `build_module_graph(scope: Scope, roots: list[Path], *, include_type_checking: bool = False) -> tuple[dict[str, ModuleNode], dict[str, set[str]]]` — Scan source roots into a module map + internal import graph.
- `run(scope: Scope, roots: list[Path], config: DepsConfig) -> int` — Execute the full dependency-analysis pipeline.
- `main() -> int` — CLI entry point for ``forge-audit-deps``.

## `forge.audit.dup`

> _forge-audit-dup: duplicate function-body detection._

- `class CodeUnit` — One function definition extracted from the source tree.
- `_strip_docstring(body: list[ast.stmt]) -> list[ast.stmt]` _(internal)_ — Return ``body`` with a leading docstring (if any) removed.
- `_normalize_body(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str` _(internal)_ — Render the function body to canonical source (no docstring).
- `_tokenize_body(source: str) -> list[str]` _(internal)_ — Tokenize ``source`` into a stable string sequence for shingling.
- `_shingles(tokens: list[str], k: int) -> frozenset[tuple[str, ...]]` _(internal)_ — Return the set of ``k``-grams over the token sequence.
- `_walk_functions(tree: ast.Module) -> Iterable[tuple[_FuncDef, str]]` _(internal)_ — Yield every function definition with its qualified-name prefix.
- `extract_units(path: Path, *, min_tokens: int, shingle_size: int) -> list[CodeUnit]` — Extract every function-sized unit from a single file.
- `_group_by_hash(units: list[CodeUnit]) -> list[list[CodeUnit]]` _(internal)_ — Group units sharing an identical body hash.
- `_jaccard(a: frozenset[tuple[str, ...]], b: frozenset[tuple[str, ...]]) -> float` _(internal)_ — Jaccard similarity between two shingle sets.
- `_find_near_dups(units: list[CodeUnit], exact_dup_ids: set[int], *, threshold: float) -> list[tuple[CodeUnit, CodeUnit, float]]` _(internal)_ — Pairwise scan for near-duplicate pairs above the Jaccard threshold.
- `_find_name_collisions(units: list[CodeUnit], exact_dup_ids: set[int]) -> list[list[CodeUnit]]` _(internal)_ — Group units sharing a bare name across files but with different bodies.
- `_exact_severity(paths: set[str]) -> Severity` _(internal)_ — Pick severity for an exact-duplicate group.
- `_build_exact_findings(groups: list[list[CodeUnit]]) -> tuple[list[Finding], set[int]]` _(internal)_ — Render exact-duplicate groups as ``Finding`` records.
- `_build_near_findings(pairs: list[tuple[CodeUnit, CodeUnit, float]]) -> list[Finding]` _(internal)_ — Render near-duplicate pairs as ``Finding`` records.
- `_build_name_findings(groups: list[list[CodeUnit]]) -> list[Finding]` _(internal)_ — Render name-collision groups as informational findings.
- `_summary(n_units: int, n_exact: int, n_near: int, n_name: int, n_changed: int | None = None) -> str` _(internal)_ — Render the one-paragraph audit summary.
- `class DupConfig` — Tunable knobs for the duplicate-detection pipeline.
- `_touches_changed(changed: set[str], units: Iterable[CodeUnit]) -> bool` _(internal)_ — Return whether any unit lives in a changed file.
- `run(scope: Scope, roots: list[Path], config: DupConfig) -> int` — Execute the full duplicate-detection pipeline.
- `main() -> int` — CLI entry point for ``forge-audit-dup``.

## `forge.audit.orphans`

> _forge-audit-orphans: dead-code detection via vulture._

- `class OrphansConfig` — Tunable knobs for the orphans audit.
- `_load_vulture() -> object` _(internal)_ — Import the vulture module or exit with an install hint.
- `_severity(confidence: int) -> Severity` _(internal)_ — Map a vulture confidence percentage to a finding severity.
- `_build_findings(items: list[object]) -> list[Finding]` _(internal)_ — Translate vulture items to ``Finding`` records.
- `_scavenge_paths(scope: Scope, roots: list[Path]) -> list[Path]` _(internal)_ — Decide what paths to hand to ``Vulture.scavenge``.
- `run(scope: Scope, roots: list[Path], config: OrphansConfig) -> int` — Execute the orphans audit.
- `main() -> int` — CLI entry point for ``forge-audit-orphans``.

## `forge.audit.suppressions`

> _forge-audit-suppressions: list every lint / type / coverage suppression._

- `class SuppressionsConfig` — Tunable knobs for the suppressions audit.
- `_line_fingerprint(line: str) -> str` _(internal)_ — Return a short stable fingerprint of *line*'s stripped text.
- `_parse_codes(raw: str | None) -> list[str]` _(internal)_ — Split a comma-separated suppression-code string into trimmed codes.
- `resolve_ruff_rule(code: str, cache: dict[str, tuple[str, str] | None]) -> tuple[str, str] | None` — Return ``(name, summary)`` for a ruff rule code, or ``None`` if unknown.
- `_noqa_findings(path: str, line_no: int, line: str, rule_cache: dict[str, tuple[str, str] | None]) -> list[Finding]` _(internal)_ — Build findings for any ``# noqa`` directive on ``line``.
- `_type_ignore_findings(path: str, line_no: int, line: str) -> list[Finding]` _(internal)_ — Build findings for any ``# type: ignore`` directive on ``line``.
- `_pragma_findings(path: str, line_no: int, line: str) -> list[Finding]` _(internal)_ — Build findings for ``# pragma: no cover`` directives on ``line``.
- `_iter_comments(text: str) -> list[tuple[int, str]]` _(internal)_ — Yield ``(line_no, line_text)`` for every line that holds a COMMENT.
- `_scan_file(path: Path, rule_cache: dict[str, tuple[str, str] | None]) -> list[Finding]` _(internal)_ — Scan one source file for suppression directives.
- `run(scope: Scope, roots: list[Path], config: SuppressionsConfig) -> int` — Execute the suppressions audit.
- `main() -> int` — CLI entry point for ``forge-audit-suppressions``.

## `forge.backlog_index`

> _forge-backlog-index — render and write the ``📋 Backlog Index`` issue._

- `class BacklogSource` — The GitHub reads the Index needs; every method returns None on failure.
  - `open_issues(self) -> list[Issue] | None` — Return every open issue, comments included.
  - `open_issue_count(self) -> int | None` — Return how many issues GitHub counts as open.
  - `repo_slug(self) -> str | None` — Return the repository's ``owner/name``.
- `class Lane` — A caller-declared extra section whose issues leave the tier sections.
- `class IndexInputs` — Everything the render reads besides the issues themselves.
- `class Rendered` — A rendered body and how many lines each tier shed to fit.
- `safe_title(title: str) -> str` — Return *title* as inert single-line markdown.
- `_tier_of(issue: Issue) -> str | None` _(internal)_ — Return the highest tier label *issue* carries, if any.
- `_head(issue: Issue) -> str` _(internal)_ — Return the ``- #N — Title`` start every Index line shares.
- `_status_head(issue: Issue) -> str` _(internal)_ — Return a status-lane line start naming *issue*'s tier, if it has one.
- `_tier_line(issue: Issue, hidden: frozenset[str]) -> str` _(internal)_ — Return *issue*'s tier-section line, without labels the page already states.
- `_more_line(tier: str, count: int, slug: str | None) -> str` _(internal)_ — Return the line standing in for *count* trimmed entries of *tier*.
- `_blocker(issue: Issue) -> str` _(internal)_ — Return what *issue* waits on, read from its ``Requires:`` line.
- `_section(heading: str, lines: Sequence[str], count: int | None = None) -> str` _(internal)_ — Return one ``## heading (N)`` section.
- `_lane_sections(issues: Sequence[Issue], inputs: IndexInputs) -> list[str]` _(internal)_ — Return the status lanes that follow the tier sections.
- `_compose(issues: Sequence[Issue], tiers: Mapping[str, list[Issue]], keep: Mapping[str, int], inputs: IndexInputs) -> str` _(internal)_ — Return the body with each tier cut to its first ``keep[tier]`` lines.
- `render(issues: Iterable[Issue], inputs: IndexInputs, *, max_chars: int = BODY_LIMIT) -> Rendered | None` — Render the Index body, trimming the lowest tiers until it fits.
- `_plan_dates(issues: Iterable[Issue], source: PermissionSource) -> dict[int, str]` _(internal)_ — Return each plan-ready issue's validated date from its authenticated plan.
- `gh_issue_edit(number: int, body: str) -> int` — Overwrite issue *number*'s body with *body* via ``gh issue edit``.
- `class RunOptions` — What the caller asked for on the command line.
- `class _RefusedError` _(internal)_ — A guard stopped the run; carries the exit code and the line to print.
- `_is_fresh(index: Issue, within_hours: int) -> bool` _(internal)_ — Return whether the Index was rewritten inside *within_hours*.
- `_locate_index(source: BacklogSource) -> tuple[Issue, list[Issue]]` _(internal)_ — Return the Index issue and every other open issue.
- `_checked_render(listed: list[Issue], inputs: IndexInputs, max_chars: int) -> Rendered` _(internal)_ — Render the body, refusing one that is oversized or empty.
- `run(source: BacklogSource, options: RunOptions, write: Callable[[int, str], int] = gh_issue_edit) -> int` — Read the backlog, render the Index and write it when every guard passes.
- `_lane_arg(value: str) -> Lane` _(internal)_ — Argparse type for ``--lane LABEL=HEADING``.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Return the ``forge-backlog-index`` argument parser.
- `main(argv: list[str] | None = None, source: BacklogSource | None = None, write: Callable[[int, str], int] = gh_issue_edit) -> int` — Run ``forge-backlog-index``.

## `forge.changelog`

> _Changelog-parsing primitives shared by forge's release tooling._

- `release_headings(text: str) -> set[str]` — Return the set of ``## v<semver>`` release headings in *text*.
- `changelog_lacks_entry(changelog_text: str, tag: str) -> bool` — Return ``True`` when *changelog_text* has no ``## <tag>`` heading.
- `_recognized_version(token: str) -> str | None` _(internal)_ — Return the ``vX.Y.Z`` a heading *token* names, or ``None``.
- `top_release_heading(text: str) -> str | None` — Return the first (topmost) recognized ``vX.Y.Z`` release heading.
- `_top_heading_span(text: str) -> tuple[int, int]` _(internal)_ — Return the ``(start, end)`` character span of the top release heading line.
- `changelog_version_findings(text: str, latest_tag: str | None) -> list[str]` — Validate *text*'s release headings against each other and *latest_tag*.
- `action_items(text: str) -> list[tuple[str, str]]` — Return ``(version, action)`` pairs for every ``**Action:**`` line.
- `_governing_versions(text: str) -> list[str | None]` _(internal)_ — Map each line in *text* to its governing release version heading.
- `_env_no_version() -> str | None` _(internal)_ — Return the name of the first truthy opt-out env var, or ``None``.
- `wants_no_version(repo_root: Path) -> str | None` — Return the fired no-version signal, or ``None`` when none is set.
- `_section_content(text: str) -> dict[str, set[str]]` _(internal)_ — Map each release version to its normalized non-heading content lines.
- `stranded_added_versions(old_text: str, new_text: str, latest_tag: str | None, *, ignore_new_sections: bool = False) -> list[str]` — Return released versions whose sections gained content vs *old_text*.
- `released_deleted_versions(old_text: str, new_text: str, latest_tag: str | None) -> list[str]` — Return released versions whose sections lost content vs *old_text*.
- `_version_heading_span(text: str, version: str) -> tuple[int | None, int | None]` _(internal)_ — Return the character span of *version*'s heading line plus its newline.
- `restrand_changelog(old_text: str, new_text: str, latest_tag: str, bump: str) -> str` — Move entries stranded under released headings to the next open slot.

## `forge.changelog_fragments`

> _forge-changelog — changelog fragments: validation, discovery, assembly._

- `class Fragment` — One parsed pending changelog fragment.
- `class AssemblyPlan` — What one assembly run writes: per-tag backfill plus an optional mint.
  - `fragments(self) -> list[Fragment]` — Every fragment the assembly consumes, tagged groups first.
- `_parse_and_validate_filename(name: str) -> tuple[str, str, list[str]]` _(internal)_ — Validate filename and extract slug and type.
- `_parse_bump_line_and_body(path: Path, lines: list[str]) -> tuple[str, str, int, list[str]]` _(internal)_ — Validate bump line and extract level, body and the body's file line.
- `_check_no_versions_or_headings(name: str, body: str, body_line: int) -> list[str]` _(internal)_ — Check for version-shaped strings and embedded headings.
- `fragment_bullets(body: str) -> list[str]` — Return the body's bullets, one string each, continuations folded in.
- `_check_bullets(name: str, body: str) -> list[str]` _(internal)_ — Check the body starts with a ``- `` bullet and every line continues one.
- `_bullet_verdicts(body: str) -> list[tuple[str, int, str]]` _(internal)_ — Return every bullet with its word count and its length verdict.
- `advised_bullets(body: str) -> list[tuple[str, int]]` — Return the bullets over the ceiling that are still accepted.
- `refused_bullets(body: str) -> list[tuple[str, int]]` — Return the bullets long enough to refuse the commit.
- `_worst_quoted(bullets: list[tuple[str, int]]) -> tuple[str, int]` _(internal)_ — Return the longest bullet, quotable, with its word count.
- `verbose_entry_note(body: str) -> str | None` — Return an advisory when a fragment's bullets are longer than needed.
- `overlong_bullet_refusal(body: str) -> str | None` — Return the refusal for a fragment carrying a bullet of prose.
- `_check_major_carries_upgrade_notes(name: str, ftype: str, level: str) -> list[str]` _(internal)_ — Require a ``major`` fragment to be the ``upgrade`` lane itself.
- `validate_fragment(path: Path) -> tuple[Fragment | None, list[str]]` — Parse *path* into a :class:`Fragment`, collecting every violation.
- `_validate_fragment_text(path: Path, text: str) -> tuple[Fragment | None, list[str]]` _(internal)_ — Apply :func:`validate_fragment`'s contract to *text* as *path*'s content.
- `discover_fragments(root: Path) -> list[Path]` — Return pending fragment files under ``changelog.d/``, filename-sorted.
- `max_level(fragments: list[Fragment]) -> str` — Return the strongest bump level among *fragments*.
- `assemble_changelog(text: str, fragments: list[Fragment], version: str, *, date: str = '') -> str` — Insert a new release heading built from *fragments* into *text*.
- `_collect_valid_fragments(root: Path) -> tuple[list[Fragment], list[str]]` _(internal)_ — Parse every pending fragment, splitting valid ones from errors.
- `check_pending(root: Path) -> list[str]` — Validate every pending fragment under *root*.
- `check_staged(root: Path, paths: list[str]) -> list[str]` — Validate the staged (index) copy of each fragment in *paths*.
- `staged_fragment(root: Path, rel: str) -> tuple[Fragment | None, list[str]]` — Return the staged copy of the fragment at *rel*, parsed.
- `branch_added_fragments(root: Path, *, base_ref: str | None = None) -> list[str]` — Return the fragment paths this branch adds and the base does not have.
- `_fragments_in_tag_tree(root: Path, tag: str, *, check: bool = False) -> set[str]` _(internal)_ — Return the repo-relative fragment paths present in *tag*'s tree.
- `class TagGap` — A default-branch commit that brought fragments no tag names.
- `_tagged_commits(root: Path) -> dict[str, str]` _(internal)_ — Map each ``v*`` tag's commit SHA to the tag name.
- `tag_gaps(root: Path, *, since: str | None = None) -> list[TagGap]` — Find commits that added fragments but carry no tag of their own.
- `_earliest_tag_holding(root: Path, fragments: tuple[str, ...]) -> str | None` _(internal)_ — Return the oldest ``v*`` tag whose tree holds any of *fragments*.
- `_partition_by_release_tag(root: Path, fragments: list[Fragment]) -> tuple[list[tuple[str, list[Fragment]]], list[Fragment]]` _(internal)_ — Group *fragments* by the earliest tag whose tree holds each one.
- `plan_assembly(root: Path, latest_tag: str) -> AssemblyPlan | None` — Plan the assembly: tag-aware version and per-tag fragment groups.
- `_cmd_tag_gaps(root: Path, since: str | None) -> int` _(internal)_ — Report default-branch commits whose fragments got no tag of their own.
- `_cmd_check(root: Path) -> int` _(internal)_ — Report on pending fragments; gate on validity.
- `_assemble_and_stage(root: Path, fragments: list[Fragment], version: str, date: str, *, delete: bool) -> int` _(internal)_ — Assemble *fragments* into ``CHANGELOG.md`` under *version*; maybe stage.
- `_read_changelog(root: Path) -> str` _(internal)_ — Return ``CHANGELOG.md``'s text, or ``""`` when the file does not exist.
- `_write_assembly(root: Path, text: str, fragments: list[Fragment], *, delete: bool) -> None` _(internal)_ — Write the assembled changelog and, when asked, stage it with the deletions.
- `_render_assembly(root: Path, text: str, plan: AssemblyPlan, date: str) -> str` _(internal)_ — Insert every heading the plan owes into *text*, newest ending on top.
- `_cmd_assemble(root: Path, version: str, date: str, *, delete: bool) -> int` _(internal)_ — Collate pending fragments into ``CHANGELOG.md`` under *version*.
- `_cmd_next_version(root: Path) -> int` _(internal)_ — Print the computed next release version, tag-aware.
- `_describe_plan(plan: AssemblyPlan) -> str` _(internal)_ — Return the one-line ``next-version`` verdict for the assembly plan.
- `_cmd_release(root: Path, date: str) -> int` _(internal)_ — Prepare the release commit: assemble the changelog, all staged.
- `_stage_release(root: Path, date: str, plan: AssemblyPlan) -> int` _(internal)_ — Assemble the release per *plan*, staged.
- `fragments_new_since_tag(root: Path, tag: str | None) -> list[Path]` — Return pending fragments absent from *tag*'s tree — the newly merged.
- `_tag_exists(root: Path, version: str) -> bool` _(internal)_ — Check if a tag exists in the local repository.
- `_validate_auto_tag_fragments(new_paths: list[Path]) -> tuple[list[Fragment], list[str]]` _(internal)_ — Validate fragments and separate valid ones from errors.
- `_create_and_push_tag(root: Path, version: str, level: str, n_fragments: int) -> int` _(internal)_ — Create and push an annotated tag, handling concurrent-runner races.
- `_cmd_auto_tag(root: Path) -> int` _(internal)_ — Tag the current commit from its newly merged fragments (CI seam).
- `assembly_branch(version: str) -> str` — Return the branch name an assembly for *version* belongs on.
- `_assembly_pr_body(plan: AssemblyPlan) -> str` _(internal)_ — Render the assembly PR body.
- `_gate_evidence(root: Path) -> tuple[bool, str]` _(internal)_ — Run the versioning gates and format PR-body evidence.
- `_computed_next_version(root: Path, cmd: str, *, none_pending_rc: int) -> tuple[int | None, AssemblyPlan | None]` _(internal)_ — Run the shared version-computation guard for a subcommand.
- `_gh_preflight() -> int | None` _(internal)_ — Refuse loudly up front when ``gh`` is missing or unauthenticated.
- `_cmd_release_pr(root: Path, date: str, *, draft: bool) -> int` _(internal)_ — Open the assembly PR for the pending fragments (scheduled CI seam).
- `_stage_and_commit_assembly(root: Path, date: str, plan: AssemblyPlan) -> int` _(internal)_ — Stage and commit the assembly changelog and manifest.
- `_publish_assembly_pr(root: Path, plan: AssemblyPlan, *, date: str = '', draft: bool = False) -> int` _(internal)_ — Branch, stage, commit, push the assembly and open its PR.
- `_push_and_open_pr(root: Path, branch: str, plan: AssemblyPlan, base_branch: str, *, draft: bool) -> int` _(internal)_ — Push the assembly branch and open its PR, deferring to race winners.
- `_restrand_old_text(root: Path) -> str | None` _(internal)_ — Return the comparison-point ``CHANGELOG.md`` for the restrand.
- `_restrand_preflight(root: Path) -> int | tuple[Path, str, str, str]` _(internal)_ — Resolve restrand preconditions or the early-exit code for a missing one.
- `_cmd_restrand(root: Path, bump: str) -> int` _(internal)_ — Repair stranded changelog entries mechanically; stage the result.
- `main(argv: list[str] | None = None) -> int` — Run the ``forge-changelog`` CLI.

## `forge.ci_tree_gate`

> _Answer one question for CI: has this exact tree already passed its suite?_

- `class Decision` — One verdict, with the evidence or the reason behind it.
- `class _Local` _(internal)_ — What the checkout itself says, before any API call.
- `class _Job` _(internal)_ — The passing job a skip rests on.
- `_run(reason: str) -> Decision` _(internal)_ — Build a not-verified verdict.
- `_api_json(*args: str) -> object | None` _(internal)_ — Return a parsed `gh api` response, or None when anything failed.
- `_local_facts(root: Path) -> _Local | str` _(internal)_ — Collect what the checkout can answer on its own.
- `_merged_pr_for(slug: str, head_sha: str) -> dict[str, object] | str` _(internal)_ — Find the single merged pull request whose merge produced *head_sha*.
- `_pr_head_sha(pull: dict[str, object]) -> str | None` _(internal)_ — Return the head commit SHA of *pull*, or None when absent.
- `_pr_head_origin(found: dict[str, object]) -> tuple[str, str] | None` _(internal)_ — The repository and branch a pull request's head commit lived on.
- `_head_tree(slug: str, pr_head: str) -> str | None` _(internal)_ — Return the tree SHA of *pr_head*, read from the API.
- `_parent_is_contained(slug: str, pr_head: str, parent_sha: str) -> bool | None` _(internal)_ — Whether *parent_sha* is an ancestor of *pr_head*.
- `_workflow_path(workflow_ref: str | None) -> str | None` _(internal)_ — Read the workflow file's path out of a ``$GITHUB_WORKFLOW_REF`` value.
- `_run_is_this_pulls(run: dict[str, object], origin: tuple[str, str], pr_head: str) -> bool` _(internal)_ — Whether *run* belongs to the pull request *origin* describes.
- `_matching_run(slug: str, pr_head: str, workflow_path: str, origin: tuple[str, str]) -> dict[str, object] | str` _(internal)_ — Find this workflow's own pull-request run for *pr_head*.
- `_run_jobs(slug: str, run_id: int) -> list[dict[str, object]] | str` _(internal)_ — List the job objects of run *run_id*, or the reason the list is unusable.
- `_job_verdict(slug: str, run_id: int, check_name: str) -> str | None` _(internal)_ — Judge the job called *check_name* inside run *run_id*.
- `_job_evidence(slug: str, pr_head: str, *, check_name: str | None, workflow_path: str | None, origin: tuple[str, str]) -> _Job | str` _(internal)_ — Establish that a named job of this workflow passed on *pr_head*.
- `_same_tested_tree(local: _Local, pr_head: str) -> str | None` _(internal)_ — Whether *pr_head* was tested at this checkout's tree.
- `_against_pull(local: _Local, *, check_name: str | None, workflow_path: str | None) -> Decision` _(internal)_ — Compare the checkout with the pull request that landed it.
- `decide(root: Path, *, check_name: str | None, workflow_path: str | None, event_name: str | None, ci: bool) -> Decision` — Decide whether HEAD's tree has already passed its suite.
- `decision_line(decision: Decision) -> str` — Render the one line a reader scans in a CI log.
- `_write_github_output(decision: Decision) -> None` _(internal)_ — Append ``verified`` to ``$GITHUB_OUTPUT`` when that file is set.
- `_parser() -> argparse.ArgumentParser` _(internal)_ — Build the argument parser.
- `_announce_fault(exception_name: str) -> None` _(internal)_ — Raise a GitHub warning annotation for a fault inside the gate.
- `main(argv: list[str] | None = None) -> int` — Print whether HEAD's tree has already passed, and why.

## `forge.claude_settings_schema`

> _Shared schema for the consumer ``.claude/settings.json`` forge block._

- `scaffold() -> dict[str, object]` — Return a fresh deep copy of the empty-file settings scaffold.

## `forge.commit`

> _forge-commit — commit named files, push them only with evidence._

- `class CommitRefusedError` — A guard refused the request; the message says which and why.
- `class Request` — What the caller asked forge-commit to do.
- `check_message(message: str) -> None` — Refuse a commit message forge's rules forbid.
- `check_budget_and_attribution(message: str) -> None` — Warn about a long message, and refuse AI attribution.
- `current_branch(root: Path) -> str` — The checked-out branch, refused when protected or detached.
- `refuse_mid_merge(root: Path) -> None` — Refuse while a merge is in progress: merges belong to ``forge-update-branch``.
- `check_verdict(root: Path) -> None` — Refuse unless the latest pre-commit verdict passed on this tree.
- `_verdict_detail(lines: list[str]) -> str` _(internal)_ — Return the verdict rows a refusal must show, plus its closing line.
- `_refresh_index_steps(root: Path, lines: list[str]) -> tuple[bool, list[str]]` _(internal)_ — Re-run the index-reading steps when staging alone staled them.
- `_staged_blobs(root: Path) -> dict[str, str]` _(internal)_ — Return the blob hash the index holds for each staged path.
- `_git_paths(root: Path, *args: str) -> set[str]` _(internal)_ — Run a ``-z`` path-listing git command and return its paths.
- `_staged(root: Path, *diff_filter: str) -> set[str]` _(internal)_ — Paths currently staged, a rename counted as its old and new path.
- `stage_exactly(root: Path, paths: tuple[str, ...]) -> None` — Stage *paths* and refuse when the index then holds anything else.
- `committed_paths(root: Path) -> set[str]` — Paths the HEAD commit changed.
- `check_publication_evidence(root: Path, branch: str) -> None` — Refuse a push that lacks publication evidence (FOUNDATION §6, first half).
- `push(root: Path, branch: str, *, tool: str = 'forge-commit') -> int` — Push *branch* once the verdict and publication-evidence gates pass.
- `commit_and_push(root: Path, request: Request) -> int` — Run the guarded commit, then the push.
- `checkpoint(root: Path, message: str, *, push_after: bool = False) -> int` — Commit the whole working tree as a ``wip-sync:`` checkpoint.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — The CLI surface.
- `_check_push_only_args(args: argparse.Namespace) -> None` _(internal)_ — Refuse a ``--push-only`` invocation that also carries commit arguments.
- `_check_wip_sync_args(args: argparse.Namespace) -> None` _(internal)_ — Refuse a ``--wip-sync`` invocation that carries files or a base.
- `_validated_base(root: Path, base: str | None) -> str | None` _(internal)_ — Validate an explicit ``--base`` ref, returning it unchanged when valid.
- `_dispatch(args: argparse.Namespace, root: Path) -> int` _(internal)_ — Route parsed arguments to push-only or a guarded commit.
- `main(argv: list[str] | None = None) -> int` — Entry point for ``forge-commit``.

## `forge.config`

> _Read a repo's configuration: forge's own, and pytest's where it matters._

- `is_agent_definition(path: Path) -> bool` — Say whether a Markdown file in an agents dir defines an agent.
- `detect_source_dirs(repo_root: Path) -> list[str]` — Smart-detect the repo's source roots when ``source_dirs`` is unset.
- `detect_test_dirs(repo_root: Path) -> list[str]` — Smart-detect the repo's test roots when ``test_dirs`` is unset.
- `class ForgeConfig` — Repo configuration sourced from ``[tool.forge]``.
- `read_pyproject_raw(repo_root: Path) -> dict` — Return the full parsed ``pyproject.toml`` dict, or ``{}`` on failure.
- `class PytestIgnores` — What pytest's own configuration says not to collect.
  - `ignores(self, relpath: str) -> bool` — Return whether pytest's config excludes *relpath*.
- `_ignores_from_settings(settings: Mapping[str, object]) -> PytestIgnores` _(internal)_ — Build :class:`PytestIgnores` from one config file's pytest settings.
- `_ini_pytest_settings(path: Path, section: str) -> dict[str, object] | None` _(internal)_ — Return one ini-style file's pytest section, or None when it has none.
- `_toml_table(path: Path, keys: tuple[str, ...]) -> dict[str, object] | None` _(internal)_ — Read one nested table out of a TOML file.
- `_pyproject_pytest_settings(repo_root: Path) -> dict[str, object] | None` _(internal)_ — Return pyproject's pytest settings table, or None when it has none.
- `read_pytest_ignores(repo_root: Path) -> PytestIgnores` — Return the ignore rules from whichever config file pytest would use.
- `is_fragments_mode(repo_root: Path) -> bool` — Return whether the repo runs changelog fragments mode.
- `read_tool_forge_section(repo_root: Path, section: str = '') -> dict` — Return a ``[tool.forge.<section>]`` table, or ``{}`` when absent.
- `precommit_step_lists(repo_root: Path) -> tuple[list[str], list[str]]` — Return the repo's ``[tool.forge.precommit]`` enable and disable lists.
- `step_opted_in(repo_root: Path, step: str) -> bool` — Report whether the repo opted in to an opt-in pre-commit step.
- `_read_toml_file(path: Path) -> dict | None` _(internal)_ — Parse a standalone TOML file, degrading to ``None`` on any failure.
- `_deep_merge(base: dict, overlay: dict) -> dict` _(internal)_ — Overlay *overlay* onto *base*, merging nested tables key by key.
- `_log_model_overrides(base: dict, overlay: dict, source: str) -> None` _(internal)_ — Log, at debug level, the keys where the inline table wins.
- `_model_file_in_repo(repo_root: Path, relative: str) -> Path | None` _(internal)_ — Resolve a model-file path, refusing one that leaves the repository.
- `resolve_model_section(repo_root: Path) -> dict | None` — Resolve the C4 model table — a model file overlaid with inline keys.
- `load_config(repo_root: Path) -> ForgeConfig` — Read ``[tool.forge]`` from *repo_root*'s ``pyproject.toml``.
- `class ConfigValueError` — A ``[tool.forge]`` value has a shape it cannot be used with.
- `str_list(section: dict, key: str, *, where: str) -> list[str]` — Read *key* from *section* as a list of strings, refusing other shapes.
- `_warn_dropped_root(root: str, reason: str) -> None` _(internal)_ — Warn once that *root* was dropped from a scan, with *reason*.
- `_existing_dirs(repo_root: Path, dirs: list[str]) -> list[str]` _(internal)_ — Filter *dirs* to existing in-repo paths, de-duplicated, order-preserving.
- `_warn_paths_additive(tool: str) -> None` _(internal)_ — Warn once that *tool*'s ``paths`` now adds to the declared roots.
- `_part_dirs(repo_root: Path, forge: dict, selected: list[str], *, where: str) -> list[str]` _(internal)_ — Resolve named layout *selected* parts to their declared directories.
- `resolve_tool_roots(repo_root: Path, tool: str, *, include_tests: bool = False) -> list[str]` — Resolve the scan roots a layout-consuming *tool* should use.
- `declared_layout_dirs(repo_root: Path, *, include_tests: bool = True) -> list[str] | None` — Return the explicitly declared layout dirs, or ``None`` if undeclared.
- `resolve_test_naming_roots(repo_root: Path) -> list[str]` — Resolve the *test-only* roots the test-naming check scans.
- `filter_under_roots(files: list[str], roots: list[str]) -> list[str]` — Keep only *files* that live under one of *roots* (source-tree scoping).
- `path_under_roots(path: str, roots: Sequence[str], *, empty: bool, repo_root: Path | None = None) -> bool` — Return whether *path* lies under one of the declared *roots*.
- `filter_excluded(files: list[str], globs: list[str]) -> list[str]` — Drop *files* matching any exclude *glob*.
- `select_diff_files(repo_root: Path, *, roots: list[str] | None = None, apply_exclude: bool = False, drop_deleted: bool = True, suffix: str = '.py') -> list[str]` — Select the modified files a diff-scoped step should check.
- `tracked_files_under_roots(repo_root: Path, roots: list[str], *, suffix: str = '.py') -> list[str]` — Select the git-tracked files under *roots*, minus repo-wide excludes.
- `_warn_untracked_under_roots(repo_root: Path, roots: list[str], suffix: str) -> None` _(internal)_ — Warn (dev-loop only) when untracked source under *roots* goes unscanned.
- `summarize_paths(paths: list[str], *, limit: int = 10) -> str` — Render *paths* as one bounded, printable line of quoted names.
- `_quotable_name(path: str) -> str` _(internal)_ — Return *path* made safe to quote inside a backtick code span.
- `installed_console_scripts(name: str) -> set[str] | None` — Return *name*'s installed ``console_scripts`` entry-point names.

## `forge.continuation`

> _forge-continuation — keep ``.plan/CONTINUATION.md``'s status panel current._

- `_no_pr(root: Path) -> PrState` _(internal)_ — Return the PR fields for a branch with no open PR.
- `read_pr_state(root: Path) -> PrState | None` — Read the current branch's open PR from GitHub.
- `refresh_state(root: Path, *, with_pr: bool = False, attempt: str | None = None) -> int` — Rewrite the status panel, optionally re-reading the PR first.
- `_query_reference_states(root: Path, numbers: list[int]) -> dict | None` _(internal)_ — Fetch issue/PR states for *numbers* in one batched GraphQL call.
- `_landed_references(root: Path, numbers: list[int]) -> set[int] | None` _(internal)_ — Return which referenced issue/PR numbers are closed or merged.
- `_stale_line_count(root: Path, text: str) -> int | None` _(internal)_ — Count written-section lines that name landed (closed/merged) work.
- `check_note(root: Path, *, strict: bool = False) -> int` — Report the written section's usage, budgets, orphans and staleness.
- `clean_details(root: Path, *, days: int, yes: bool) -> int` — Delete old, unreferenced detail files beside the note.
- `reset_note(root: Path, *, force: bool = False) -> int` — Replace the written section with a skeleton and regenerate the panel.
- `_live_work_signals(root: Path, text: str) -> list[str]` _(internal)_ — Return live-work signals visible in the current panel text.
- `_is_legacy_note(text: str) -> bool` _(internal)_ — Return whether *text* still carries a retired ledger heading.
- `_collapse_landed_lines(root: Path, text: str) -> str` _(internal)_ — Collapse written lines naming landed work to ``- PR #N merged``.
- `_write_note_atomically(path: Path, text: str) -> bool` _(internal)_ — Write the note via mkstemp+rename, refusing a symlink at *path*.
- `handoff(root: Path) -> int` — Run the pre-``/clear`` handoff ritual.
- `_prepare_handoff_note(root: Path) -> int` _(internal)_ — Collapse landed-PR lines in the note's written section, in place.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the ``forge-continuation`` argument parser.
- `main(argv: list[str] | None = None, *, repo_root: Path | None = None) -> int` — Run ``forge-continuation``.

## `forge.continuation_state`

> _The ``.plan/CONTINUATION.md`` status panel — format, local state, rewrite._

- `sanitize(value: object, *, limit: int = _VALUE_MAX) -> str` — Reduce *value* to a single panel-safe token.
- `class PrState` — The open PR's fields, labelled with the PR head they were read at.
  - `values(self) -> dict[str, str]` — Return the panel values keyed by :data:`PR_KEYS`.
- `class LocalState` — What git alone says about the working copy.
- `short_head(root: Path) -> str` — Return the short HEAD SHA.
- `collect_local_state(root: Path) -> LocalState` — Read the panel's git-only fields, offline.
- `_count(value: int | None) -> str` _(internal)_ — Render an optional count.
- `_fragments_value(names: tuple[str, ...]) -> str` _(internal)_ — Render the fragment list as one bounded line.
- `render_panel(local: LocalState, *, attempt: tuple[str, str | None], pr: dict[str, tuple[str, str | None]], updated: str) -> str` — Render the whole panel block, markers included.
- `marker_problems(text: str) -> list[str]` — Return why *text*'s panel markers cannot be rewritten safely.
- `panel_span(text: str) -> tuple[int, int] | None` — Return the panel block's ``[start, end)`` offsets in *text*.
- `written_section(text: str) -> str` — Return the note minus its panel block.
- `written_line_count(text: str) -> int` — Count the written section's lines, ignoring surrounding blank lines.
- `_strip_code_fences(text: str) -> str` _(internal)_ — Drop fenced code blocks so their lines are never counted or parsed.
- `written_item_count(text: str) -> int` — Count the written section's items: top-level block starters.
- `detail_pointers(text: str) -> set[str]` — Return the detail-file paths the written section points at.
- `detail_files(root: Path) -> list[Path]` — Return the note's sibling detail files (``.plan/*.md`` minus the note).
- `orphan_details(root: Path, text: str) -> tuple[list[str], list[str]]` — Return ``(dangling pointers, orphan detail files)`` for the note.
- `migrate_legacy(text: str) -> str` — Drop the retired ledger, digest and archive pointer from *text*.
- `parse_panel(text: str) -> dict[str, tuple[str, str | None]]` — Read the existing panel's values, re-sanitized.
- `judgment_max_lines(root: Path) -> int` — Return the written section's line budget.
- `judgment_max_items(root: Path) -> int` — Return the written section's item budget.
- `note_is_ignored(root: Path) -> bool` — Return whether git ignores the note, so a write can never be committed.
- `_utc_token() -> str` _(internal)_ — Return the current UTC time as a panel-safe token.
- `_pr_fields(pr: PrState | None) -> dict[str, tuple[str, str | None]]` _(internal)_ — Return fresh PR fields, or ``unknown`` when GitHub was not read.
- `write_state(root: Path, *, attempt: str | None = None, pr: PrState | None = None) -> WriteOutcome` — Rewrite the note's status panel, migrating an old-format note first.

## `forge.design_anchors`

> _Shared anchor model for the design-document checks: what the code says._

- `digest_name_map(module_paths: Mapping[str, str]) -> dict[str, str]` — Map every digest module name to its import-graph module name.
- `_digest_signature(line: str, opener: str) -> str | None` _(internal)_ — Extract the signature from one digest bullet, without its summary.
- `_signature_name(signature: str) -> str | None` _(internal)_ — Return the bare symbol name a digest signature declares.
- `_digest_entry(line: str) -> tuple[bool, str, str] | None` _(internal)_ — Read one digest bullet as ``(is_method, name, signature)``.
- `parse_digest(text: str, module_names: Mapping[str, str] | None = None) -> dict[str, str]` — Parse API-digest markdown into qualified name → signature.
- `moved_signatures(before: Mapping[str, str], after: Mapping[str, str]) -> set[str]` — Return the names whose signature differs between two digests.
- `is_anchored(name: str, symbols: Iterable[str]) -> bool` — Report whether a record's ``symbols`` list anchors *name*.
- `class SourceIndex` — What exists in the source roots.
  - `exists(self, name: str) -> bool` — Report whether *name* is a known module or symbol.
- `_assigned_names(node: ast.stmt) -> Iterator[str]` _(internal)_ — Yield the plain names an assignment statement binds.
- `_nested_bodies(node: ast.stmt) -> Iterator[list[ast.stmt]]` _(internal)_ — Yield the statement blocks of a conditional or guarded definition.
- `_defined_names(body: list[ast.stmt], prefix: str) -> Iterator[str]` _(internal)_ — Yield every dotted name a statement block defines.
- `module_symbols(module: str, source: str) -> set[str] | None` — Index the dotted names one module's source defines.
- `index_sources(root: Path, module_paths: Mapping[str, str]) -> SourceIndex` — Build the existence index for a known set of modules.
- `build_source_index(root: Path) -> SourceIndex` — Index the repository's source roots.
- `defined_tests(source: str) -> set[str] | None` — Index the test names a test file defines, without collecting it.
- `goal_line(source: str | None) -> str` — Return the first docstring line of a module's source.
- `read_repo_file(root: Path, rel: str) -> str | None` — Read a file named by a document, refusing paths outside the repo.
- `read_working_digest(root: Path) -> str | None` — Read the API digest of the tree under review.

## `forge.design_diff`

> _Classify a committed change by how far it reaches into the design._

- `class DiffFacts` — Everything the classification reads, gathered from git beforehand.
- `class DiffReport` — A classified change.
- `is_declared_document(path: str, model_path: str) -> bool` — Report whether a path is a declared design document.
- `is_gate_file(path: str, globs: Sequence[str]) -> bool` — Report whether a path is a file that judges changes.
- `_goal_reasons(facts: DiffFacts) -> Iterator[str]` _(internal)_ — Yield a reason per package whose goal line moved.
- `_anchor_reasons(facts: DiffFacts, moved: set[str]) -> Iterator[str]` _(internal)_ — Yield a reason per record anchoring a signature that moved.
- `_changing_reasons(facts: DiffFacts, moved: set[str]) -> list[str]` _(internal)_ — List every reason the change reaches the design itself.
- `_is_public(name: str) -> bool` _(internal)_ — Report whether a qualified name is public at every level.
- `_visible_helps(facts: DiffFacts, moved: set[str]) -> list[str]` _(internal)_ — List what makes a change visible in the design without changing it.
- `_notes(facts: DiffFacts, klass: str) -> list[str]` _(internal)_ — List what the comparison left out.
- `classify(facts: DiffFacts) -> DiffReport` — Classify a committed change by how far it reaches into the design.
- `_rendered_size(blocks: Sequence[tuple[str, list[str]]], omitted: list[int]) -> int` _(internal)_ — Count the lines a diff report would print as it stands.
- `render_diff(report: DiffReport, facts: DiffFacts, cap: int = _DIFF_CAP) -> list[str]` — Render a report in at most *cap* lines.
- `_forge_tables(text: str | None) -> dict | None` _(internal)_ — Parse the ``[tool.forge]`` table out of ``pyproject.toml`` content.
- `_gate_globs(pyprojects: Sequence[str | None]) -> tuple[tuple[str, ...], tuple[str, ...]]` _(internal)_ — Collect the configured gate-file patterns of both revisions.
- `_tables_changed(old: str | None, new: str | None) -> dict[str, bool] | None` _(internal)_ — Compare the watched ``[tool.forge.*]`` tables of two ``pyproject.toml``.
- `_diagram_edges(text: str | None) -> frozenset[tuple[str, str]] | None` _(internal)_ — Read the edges out of a generated architecture diagram.
- `_records_at_head(root: Path) -> tuple[list[Record], tuple[str, ...]]` _(internal)_ — Read the design records as committed at the head.
- `_patch_lines(root: Path, base: str, path: str) -> tuple[str, ...]` _(internal)_ — Return the raw changed lines of one file between base and head.
- `changed_lines(patch: str) -> tuple[str, ...]` — Pick the changed lines out of a zero-context unified diff.
- `gather_diff_facts(root: Path, base: str) -> DiffFacts` — Collect from git everything the classification reads.

## `forge.design_documents`

> _Design-document formats: requirement files, design records, findings._

- `class DesignFinding` — One verdict line of a design-document check.
  - `line(self) -> str` — Render the stdout verdict line.
  - `as_audit_finding(self, audit: str) -> Finding` — Convert to the shared audit record ``write_log`` renders.
- `has_blocking(findings: Iterable[DesignFinding]) -> bool` — Report whether any finding refuses.
- `render_lines(findings: Sequence[DesignFinding], notes: Sequence[str]) -> list[str]` — Render a run as stdout lines: notes first, then one line per finding.
- `write_findings_log(root: Path, name: str, findings: Sequence[DesignFinding], notes: Sequence[str]) -> Path` — Write a check's findings to ``code_health/<name>.log``.
- `read_text(path: Path) -> str | None` — Read a UTF-8 text file, or None when it cannot be read.
- `find_test_references(text: str) -> list[tuple[str, str]]` — Return the ``(path, test name)`` pairs one line of text cites.
- `overlong_lines(lines: Sequence[str]) -> list[int]` — Return the 1-based numbers of lines over :data:`LINE_LENGTH_CAP`.
- `cited_ids(text: str) -> list[str]` — Return every requirement-ID-shaped token in *text*, in order.
- `_document_paths(root: Path, directory: str) -> list[Path]` _(internal)_ — List the markdown files directly inside a document directory.
- `class Record` — One design record.
- `_header_text(lines: Sequence[str]) -> tuple[bool, str | None]` _(internal)_ — Locate the ``toml`` header of a record.
- `_header_fields(body: str) -> tuple[dict[str, tuple[str, ...]], list[str]]` _(internal)_ — Read the five record keys out of a header body.
- `parse_record(path: str, text: str) -> Record` — Parse one design record.
- `read_records(root: Path) -> list[Record]` — Read every design record under ``docs/designs/``.
- `held_ids(records: Iterable[Record]) -> set[str]` — Return the requirement IDs some record holds with a test.
- `class Requirement` — One requirement entry.
- `class RequirementFile` — One requirement file.
- `_statement_end(lines: Sequence[str], start: int) -> int` _(internal)_ — Return the index of the first line after a statement.
- `_fenced(lines: Sequence[str]) -> tuple[set[int], int | None]` _(internal)_ — Return the indexes of lines inside fenced code blocks.
- `parse_requirements(path: str, text: str) -> RequirementFile` — Parse one requirement file into entries.
- `read_requirements(root: Path) -> list[RequirementFile]` — Read every requirement file under ``docs/requirements/``.

## `forge.design_gate`

> _forge-design-gate — enforce ``[design_gate]`` rules declared in the C4 model._

- `model_design_gate(root: Path) -> dict | None` — Return the model's ``[design_gate]`` table, or None when absent.
- `container_of(model: dict) -> dict[str, str]` — Map every component module prefix to its container name.
- `module_container(module: str, prefixes: dict[str, str]) -> str | None` — Return the container owning *module*, longest prefix wins.
- `_claimed_prefixes(modules: dict[str, ModuleNode], prefixes: dict[str, str]) -> dict[str, str]` _(internal)_ — Filter component prefixes to those backed by a real package.
- `declared_edges(model: dict) -> dict[tuple[str, str], str]` — Return declared container→container edges and their debt reason.
- `edge_findings(model: dict, modules: dict[str, ModuleNode], graph: dict[str, set[str]], *, changed_paths: set[str], model_path: str = 'c4.toml') -> list[Finding]` — Find imports between containers no ``[[relationship]]`` declares.
- `_direct_children(package: str, modules: dict[str, ModuleNode]) -> dict[str, set[str]]` _(internal)_ — Group a package's modules by their direct child segment.
- `_exempt_tables(rule: dict) -> dict[str, str]` _(internal)_ — Parse an ``exempt`` list of ``{child, reason}`` tables.
- `composes_findings(model: dict, modules: dict[str, ModuleNode], graph: dict[str, set[str]], *, changed_paths: set[str], model_path: str = 'c4.toml') -> list[Finding]` — Enforce ``[[design_gate.composes]]`` reach rules.
- `classified_findings(model: dict, modules: dict[str, ModuleNode], *, changed_paths: set[str], model_path: str = 'c4.toml') -> list[Finding]` — Find top-level packages no ``[[component]]`` claims.
- `resolve_model_path(root: Path) -> str` — Resolve the repo-relative path of the C4 model file.
- `_validate_gate_table(gate: dict, model: dict, *, strict: bool, model_path: str = 'c4.toml') -> list[Finding]` _(internal)_ — Validate the ``[design_gate]`` table against the model.
- `_skip_reason(root: Path) -> str | None` _(internal)_ — Explain why the gate checks nothing here, or None when it applies.
- `evaluate(root: Path, *, changed: bool, paths: list[str] | None = None) -> list[Finding]` — Evaluate every design-gate rule and return the findings.
- `run(root: Path, *, changed: bool, paths: list[str] | None = None) -> int` — Run the design gate: evaluate, write its log, give the exit code.
- `_write_gate_log(root: Path, findings: list[Finding], summary: str, *, changed: bool) -> None` _(internal)_ — Write ``design_gate.log`` for one gate run.
- `_gate_strict(root: Path) -> bool` _(internal)_ — Read ``[tool.forge.design_gate].strict`` (default True).
- `main() -> int` — CLI entry point for ``forge-design-gate``.

## `forge.design_query`

> _forge-design — where code belongs, what a change does to the design._

- `class RefusalError` — A question the command will not answer with a guess.
- `_changed_set(raw: list[str] | None) -> frozenset[str] | None` _(internal)_ — Turn the ``--paths`` occurrences into the changed set.
- `_say(line: str) -> None` _(internal)_ — Print one line of output, escaped.
- `class CheckRun` — What one document check found, before anything is printed or logged.
  - `blocked(self) -> bool` — Whether a finding refuses.
  - `verdict(self) -> str` — Name the outcome in one word or phrase.
- `_unchecked(root: Path, step: str, directory: str) -> CheckRun | None` _(internal)_ — Return why a document check runs nothing here, or None when it runs.
- `check_requirements(root: Path) -> CheckRun` — Run the requirement-file check without printing or logging.
- `check_records(root: Path, *, context: design_records.Context, changed: frozenset[str] | None, base: str | None) -> CheckRun` — Run the design-record check without printing or logging.
- `_report(root: Path, name: str, run: CheckRun) -> int` _(internal)_ — Print a check's lines, write its log, and return its exit code.
- `run_requirements(root: Path) -> int` — Run the requirement-file check.
- `run_records(root: Path, *, context: design_records.Context, changed: frozenset[str] | None, base: str | None) -> int` — Run the design-record check.
- `class Placement` — Where a module sits in the design.
  - `lines(self) -> list[str]` — Render the placement, one fact per line.
- `_module_goal(root: Path, module: str, index: SourceIndex) -> tuple[str, str]` _(internal)_ — Find the goal line of a module, or of its nearest existing ancestor.
- `_owning_module(name: str, index: SourceIndex) -> str` _(internal)_ — Return the module a dotted name belongs to.
- `_composes_lines(root: Path, model: Mapping, module: str) -> tuple[str, ...]` _(internal)_ — Say which composes rules own a module, or why none is given.
- `_dependencies(model: dict, component: str, container: str) -> tuple[tuple[str, ...], tuple[str, ...]]` _(internal)_ — Split the declared relationships out of a module's owners.
- `place(root: Path, module: str, components: tuple[Component, ...], index: SourceIndex, records: Iterable[Record]) -> Placement` — Place one module in the design.
- `_module_argument(root: Path, target: str) -> str` _(internal)_ — Resolve the ``where`` argument to a dotted module name.
- `_model_components(root: Path) -> tuple[Component, ...]` _(internal)_ — Load the components of the repository's C4 model.
- `run_where(root: Path, target: str, *, as_json: bool) -> int` — Answer where a module belongs.
- `_merge_base(root: Path, base: str | None) -> str` _(internal)_ — Resolve the revision a change is compared against.
- `run_diff(root: Path, base: str | None) -> int` — Classify the committed change since a base.
- `_emit_diff(root: Path, base: str | None) -> str | None` _(internal)_ — Print the classification and return the revision it compared against.
- `_gate_run(root: Path, changed: frozenset[str] | None) -> tuple[str, list[str]]` _(internal)_ — Evaluate the design gate for its verdict and its blocking findings.
- `run_all(root: Path, *, context: design_records.Context, changed: frozenset[str] | None, base: str | None) -> int` — Run ``diff``, then every gate, and give one verdict per gate.
- `_add_paths(parser: argparse.ArgumentParser) -> None` _(internal)_ — Add the repeatable ``--paths`` option.
- `_add_base(parser: argparse.ArgumentParser, purpose: str) -> None` _(internal)_ — Add the ``--base`` option.
- `_add_context(parser: argparse.ArgumentParser) -> None` _(internal)_ — Add the ``--context`` option.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Return the ``forge-design`` argument parser.
- `main() -> int` — CLI entry point for ``forge-design``.

## `forge.design_records`

> _Design-record check: a record's claims about the code must be true._

- `class Context` — When the check is asked: what a moved anchor or an open plan costs.
- `class RecordInputs` — Everything the record checks read, gathered before any is run.
- `class Outcome` — Result of a record check.
- `_blocking(record: Record, detail: str) -> DesignFinding` _(internal)_ — Build a blocking structural finding on a record.
- `_shape_findings(record: Record) -> Iterator[DesignFinding]` _(internal)_ — Yield header and size findings of one record.
- `_existence_findings(record: Record, index: SourceIndex) -> Iterator[DesignFinding]` _(internal)_ — Yield findings for names the record gets wrong about the code.
- `_test_problem(path: str, name: str, read_test: Callable[[str], str | None]) -> str | None` _(internal)_ — Check one test reference.
- `_invariant_findings(record: Record, read_test: Callable[[str], str | None]) -> Iterator[DesignFinding]` _(internal)_ — Yield findings for invariants no existing test holds.
- `_unverified_findings(record: Record) -> Iterator[DesignFinding]` _(internal)_ — Yield a reported finding per claim the author marked unverified.
- `_touched(record: Record, changed: frozenset[str] | None) -> bool` _(internal)_ — Report whether the change touches a record.
- `_anchor_findings(inputs: RecordInputs, record: Record) -> Iterator[DesignFinding]` _(internal)_ — Yield findings for signatures that moved under an untouched record.
- `_plan_findings(inputs: RecordInputs, record: Record) -> Iterator[DesignFinding]` _(internal)_ — Yield a finding for a record that still plans code.
- `_anchor_note(inputs: RecordInputs) -> str | None` _(internal)_ — Say why signatures were not compared, when they were not.
- `_record_findings(inputs: RecordInputs, record: Record) -> Iterator[DesignFinding]` _(internal)_ — Yield every finding of one record with a header.
- `_missing_changed_set() -> DesignFinding` _(internal)_ — Build the refusal for a review-time run with no changed set.
- `check_records(inputs: RecordInputs) -> Outcome` — Check design records against the code, the tests and the digest.
- `run(root: Path, *, context: Context, changed: frozenset[str] | None, base_digest: str | None) -> Outcome` — Check the design records of a repository.

## `forge.design_requirements`

> _Requirement-file check: one well-formed, attributed sentence per entry._

- `_keyword_problems(statement: str) -> Iterator[tuple[str, str]]` _(internal)_ — Yield a problem unless the statement has exactly one obligation word.
- `_sentence_problems(statement: str) -> Iterator[tuple[str, str]]` _(internal)_ — Yield a problem when the statement is not exactly one sentence.
- `_capital_problems(statement: str) -> Iterator[tuple[str, str]]` _(internal)_ — Yield problems for capitals that could be read as a second keyword.
- `_last_clause(head: str) -> tuple[int, bool] | None` _(internal)_ — Locate the clause that carries the obligation.
- `_expects_then(opening: str, head: str) -> bool` _(internal)_ — Say whether the obligation clause must open with ``then the``.
- `_conditional_problems(opening: str, head: str) -> Iterator[tuple[str, str]]` _(internal)_ — Yield clause-order problems of a ``When`` / ``If`` / ``Where`` entry.
- `_shape_problems(statement: str, keyword: re.Match[str]) -> Iterator[tuple[str, str]]` _(internal)_ — Yield problems with the sentence shape around its obligation word.
- `statement_problems(statement: str) -> list[tuple[str, str]]` — Check one requirement statement's form.
- `source_problem(source: str | None) -> str | None` — Check the attribution line that must follow a statement.
- `_entry_findings(entry: Requirement) -> Iterator[DesignFinding]` _(internal)_ — Yield the form findings of one entry.
- `_file_findings(file: RequirementFile) -> Iterator[DesignFinding]` _(internal)_ — Yield the findings that belong to a file rather than to one entry.
- `_unique_findings(entries: Sequence[Requirement]) -> Iterator[DesignFinding]` _(internal)_ — Yield a finding for every ID defined more than once.
- `_citation_sites(entries: Sequence[Requirement], records: Iterable[Record]) -> Iterator[tuple[str, str]]` _(internal)_ — Yield every place a requirement-ID-shaped token is cited.
- `_citation_findings(entries: Sequence[Requirement], records: Iterable[Record]) -> Iterator[DesignFinding]` _(internal)_ — Yield findings for cited IDs that no requirement defines.
- `_open_findings(entries: Sequence[Requirement], records: Iterable[Record]) -> Iterator[DesignFinding]` _(internal)_ — Yield a finding for every binding requirement no test holds.
- `check_requirements(files: Sequence[RequirementFile], records: Sequence[Record]) -> list[DesignFinding]` — Check parsed requirement files against the format and the records.
- `run(root: Path) -> list[DesignFinding]` — Check the requirement files of a repository.

## `forge.doctor`

> _forge-doctor — diagnose a forge install in the current environment._

- `class CheckResult` — Outcome of one diagnostic check.
- `_expected_clis() -> list[str]` _(internal)_ — Return the console-script names shipped by ``forge-scripts``.
- `_check_clis() -> list[CheckResult]` _(internal)_ — One result per expected CLI entry point on PATH.
- `_check_gh() -> list[CheckResult]` _(internal)_ — Check `gh` is installed and authenticated.
- `_check_hooks_path(repo_root: Path) -> list[CheckResult]` _(internal)_ — Report the hooks folder git will use here and whether it can gate a commit.
- `_check_version_currency(repo_root: Path) -> list[CheckResult]` _(internal)_ — Report when forge's install is behind the release its checkout is on.
- `_check_version_skew(repo_root: Path) -> list[CheckResult]` _(internal)_ — Compare forge's version across its install surfaces and flag drift.
- `_surface_pin_revision(root: Path) -> list[CheckResult]` _(internal)_ — Compare the pyproject pin's git ref against the installed build's.
- `_declared_lower_bound(repo_root: Path, tool: str) -> str | None` _(internal)_ — Return the lower bound *tool* is pinned to in an extras group.
- `_step_tool_drift(repo_root: Path, step: str, tool: str) -> CheckResult | None` _(internal)_ — Report an installed step tool older than the version this repo pins.
- `_check_step_tools(repo_root: Path) -> list[CheckResult]` _(internal)_ — Verify the external tool for each enabled pre-commit step is on PATH.
- `_artifact_path(repo_root: Path, relpath: str) -> Path` _(internal)_ — Resolve an :data:`_UNDERUSED_ARTIFACTS` path against *repo_root*.
- `_check_under_used_capabilities(repo_root: Path) -> list[CheckResult]` _(internal)_ — Surface installed-but-never-run forge capabilities.
- `_vibe_home() -> Path` _(internal)_ — Return Vibe's home directory (``VIBE_HOME`` or ``~/.vibe``).
- `_vibe_hooks_toml_result(vibe_dir: Path) -> CheckResult` _(internal)_ — Check ``.vibe/hooks.toml`` exists, parses, and every entry is strict.
- `_vibe_roster_result(vibe_dir: Path) -> CheckResult` _(internal)_ — Check the ``.vibe/forge-roster.json`` sidecar exists, parses, and maps events.
- `_vibe_agents_result(vibe_dir: Path) -> CheckResult` _(internal)_ — Check subagent TOMLs are valid and each has its prompt pair.
- `_vibe_skills_result(repo_root: Path) -> CheckResult` _(internal)_ — Check skills are published under ``.agents/skills/``.
- `_vibe_agents_md_result(repo_root: Path) -> CheckResult` _(internal)_ — Check ``AGENTS.md`` is present and in sync with its sources.
- `_vibe_dispatcher_result() -> CheckResult` _(internal)_ — Check the ``forge-hook-dispatch`` CLI is on PATH.
- `_vibe_trusted_folder_result(repo_root: Path) -> CheckResult` _(internal)_ — Check the checkout is in Vibe's trusted-folders database.
- `_check_claude_integration(repo_root: Path) -> list[CheckResult]` _(internal)_ — Check forge's Claude Code integration artifacts in this checkout.
- `_check_vibe_integration(repo_root: Path) -> list[CheckResult]` _(internal)_ — Check forge's Mistral Vibe integration artifacts in this checkout.
- `_vibe_models_result(repo_root: Path) -> CheckResult` _(internal)_ — Check .vibe/config.toml carries the forge model presets that agent pins rely on.
- `_read_model_entries(config_path: Path) -> dict[str, dict[str, object]]` _(internal)_ — Read a config.toml and key its model entries by alias.
- `_preset_problem(entries: dict[str, dict[str, object]]) -> str | None` _(internal)_ — Describe why the forge preset aliases are unusable, if they are.
- `_unresolved_agent_pins(agents_dir: Path, aliases: set[str]) -> list[str]` _(internal)_ — List generated agent files whose active_model pin has no model entry.
- `_print_human(results: list[CheckResult]) -> None` _(internal)_ — Print a human-readable report, separating blocking and INFO results.
- `main() -> int` — Run all forge-doctor checks and print the results.

## `forge.emergency`

> _forge-emergency — one-shot deferred-verification bypass with a public ledger._

- `write_state(root: Path, state: EmergencyState) -> None` — Write the sentinel file and make sure it stays out of version control.
- `_ensure_gitignored(root: Path, name: str) -> None` _(internal)_ — Append *name* to the root ``.gitignore`` when not already covered.
- `_gh(*args: str) -> subprocess.CompletedProcess[str]` _(internal)_ — Run a ``gh`` command, captured, never raising on non-zero exit.
- `_create_ledger_issue(reason: str, expires_at: str) -> int | None` _(internal)_ — File the public ledger issue; return its number, or ``None`` on failure.
- `_cmd_start(root: Path, reason: str, ttl_hours: float) -> int` _(internal)_ — Arm the one-shot bypass: ledger issue first, then the sentinel.
- `_cmd_status(root: Path) -> int` _(internal)_ — Print the sentinel state.
- `claim(root: Path, branch: str) -> int` — Reserve the armed bypass for one publish of *branch*, without spending it.
- `commit(root: Path, pr_number: int) -> int` — Spend a claimed bypass now that its PR exists.
- `release(root: Path) -> None` — Hand a claimed bypass back after a publish that created no PR.
- `_cmd_record_pr(root: Path, pr_number: int) -> int` _(internal)_ — Record the emergency PR number structurally in the sentinel.
- `_pr_mismatch(root: Path, state: EmergencyState, pr_number: int) -> str | None` _(internal)_ — Say why *pr_number* is not the emergency PR, or ``None`` when it is.
- `_repayment_evidence(state: EmergencyState) -> tuple[int | None, bool]` _(internal)_ — Return ``(pr_number, repaid)`` for the sentinel's recorded PR.
- `_clear(root: Path) -> None` _(internal)_ — Remove the sentinel and its claim lock.
- `_cmd_abandon(root: Path, state: EmergencyState, *, claimed: bool) -> int` _(internal)_ — Close the ledger of an interrupted publish that recorded no PR.
- `_cmd_end(root: Path, *, abandon: bool = False) -> int` _(internal)_ — Close the ledger when the emergency PR's verification debt is repaid.
- `_close_repaid(root: Path, state: EmergencyState, pr_number: int | None) -> int` _(internal)_ — Comment on and close the ledger once its verification debt is repaid.
- `main(argv: list[str] | None = None) -> int` — Run the ``forge-emergency`` CLI.

## `forge.emergency_state`

> _Reading the ``forge-emergency`` sentinel — the half with no dependencies._

- `class EmergencyState` — The armed (or spent) one-shot bypass recorded in the sentinel file.
- `lifecycle(state: EmergencyState | None) -> str` — Name where an emergency stands; the one place the states are derived.
- `read_state(root: Path) -> EmergencyState | None` — Return the sentinel state, or ``None`` when absent or unreadable.
- `_unexpired(state: EmergencyState | None) -> EmergencyState | None` _(internal)_ — Return *state* while its expiry is still in the future.
- `active_state(root: Path) -> EmergencyState | None` — Return the state while the emergency is still running, spent or not.
- `armed_state(root: Path) -> EmergencyState | None` — Return the state only when the bypass is currently usable.

## `forge.fix_ruff`

> _Apply ruff fixes and write ``code_health/ruff.log``._

- `_staging_snapshot(repo_root: Path, roots: list[str]) -> tuple[list[str], dict[str, bytes]] | None` _(internal)_ — Record what is staged under *roots* before ruff rewrites anything.
- `_restage_or_refuse(repo_root: Path, snapshot: tuple[list[str], dict[str, bytes]] | None) -> tuple[list[str], str | None]` _(internal)_ — Fold ruff's fixes into the files that were staged, or refuse.
- `_validate_paths(repo_root: Path, paths: list[str]) -> list[str]` _(internal)_ — Ensure every entry in *paths* resolves inside *repo_root*.
- `_repo_ruff_pin(repo_root: Path) -> str | None` _(internal)_ — Return the repo's own ruff requirement string from ``pyproject.toml``.
- `_version_tuple(version: str) -> tuple[int, ...]` _(internal)_ — Parse a dotted version string into a comparable tuple of ints.
- `_pin_bounds_allow(pin: str, version: str) -> bool` _(internal)_ — Check *version* against *pin* without the ``packaging`` dependency.
- `_specifier_allows(pin: str, version: str) -> bool` _(internal)_ — Evaluate requirement *pin* against *version*.
- `_ruff_version_mismatch(repo_root: Path, ruff_bin: str) -> str | None` _(internal)_ — Return a loud error string when the resolved ruff fails the repo pin.
- `_require_pinned_ruff(repo_root: Path) -> None` _(internal)_ — Abort unless the resolved ruff satisfies the repo's pyproject pin.
- `main() -> int` — Apply ruff fixes and write ``code_health/ruff.log``.

## `forge.forge_config`

> _forge-config — show what forge config this repo sets, and what it should._

- `class KeyDoc` — Reference-table copy for a key documented in a generated region.
- `class ConfigKey` — One ``[tool.forge.*]`` key forge reads in a consumer repo.
- `_lookup(data: dict, path: tuple[str, ...]) -> object` _(internal)_ — Return the value at *path* in nested *data*, or ``_UNSET`` if absent.
- `_section_of(key: ConfigKey) -> str` _(internal)_ — Return the section header (path without the leaf key) for *key*.
- `keys_by_section() -> list[tuple[str, list[ConfigKey]]]` — Group :data:`CONFIG_KEYS` by section, in first-appearance order.
- `_c4_model_path(key: ConfigKey) -> tuple[str, ...] | None` _(internal)_ — Return *key*'s path inside the resolved C4 model table, if it has one.
- `build_report(data: dict, repo_root: Path) -> list[str]` — Build the ``forge-config`` report lines for a repo.
- `main() -> int` — Entry point for ``forge-config``.

## `forge.gen_api_digest`

> _Generate a compact markdown API digest of a codebase's symbols._

- `class Symbol` — One top-level symbol extracted from a module.
- `class ModuleDigest` — The top-level symbols of a single module.
- `detect_roots(root: Path, explicit: list[str] | None) -> list[Path]` — Resolve the source roots to scan for Python modules.
- `_is_test_module(path: Path) -> bool` _(internal)_ — Return whether a module path is a test module to skip.
- `iter_modules(root: Path, roots: list[Path]) -> Iterator[Path]` — Yield Python module files under the given source roots.
- `_annotation(node: ast.expr | None) -> str` _(internal)_ — Render an AST annotation node as source text.
- `_format_arg(arg: ast.arg, default: ast.expr | None) -> str` _(internal)_ — Render a single argument with its annotation and default.
- `_positional_args(args: ast.arguments) -> list[str]` _(internal)_ — Render the positional (and positional-only) arguments.
- `_keyword_only_args(args: ast.arguments) -> list[str]` _(internal)_ — Render the keyword-only arguments, including the ``*`` marker.
- `format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str` — Reconstruct a function's signature from its AST node.
- `_summary_line(node: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> str` _(internal)_ — Return the first paragraph of an AST node's docstring, whitespace-normalized.
- `_is_public(name: str) -> bool` _(internal)_ — Return whether a symbol name is public.
- `_is_dunder(name: str) -> bool` _(internal)_ — Return whether a symbol name is a dunder name.
- `_class_methods(node: ast.ClassDef) -> tuple[tuple[str, str], ...]` _(internal)_ — Extract the public methods of a class.
- `extract_symbols(tree: ast.Module) -> tuple[Symbol, ...]` — Extract top-level symbols from a parsed module.
- `digest_module_name(relpath: str) -> str` — Return the dotted name the digest prints for a module file.
- `_dotted_name(path: Path, root: Path) -> str` _(internal)_ — Render a module path as a dotted name relative to the repo root.
- `build_digest(root: Path, roots: list[Path]) -> list[ModuleDigest]` — Build the per-module digest for every module under the roots.
- `_render_symbol(symbol: Symbol) -> list[str]` _(internal)_ — Render one symbol (and any methods) as markdown lines.
- `count_symbols(digests: list[ModuleDigest]) -> int` — Return the total number of top-level symbols across all modules.
- `render_digest(digests: list[ModuleDigest]) -> str` — Render the full API digest markdown document.
- `query_symbols(digests: list[ModuleDigest], pattern: str) -> list[str]` — Return digest lines whose symbol or module matches *pattern*.
- `main() -> int` — Generate, verify, or query the API digest.

## `forge.gen_c4`

> _Generate a C4 architecture model as Structurizr DSL._

- `_resolve_direction(value: str) -> str` _(internal)_ — Validate a graph-direction string, failing loudly on an unknown value.
- `_resolve_layout(value: str) -> str` _(internal)_ — Validate the HTML/PDF layout engine, rejecting the broken organic ones.
- `_includes_derived(mode: str) -> bool` _(internal)_ — Return whether *mode* includes the import-derived edges.
- `_resolve_edge_mode(value: str) -> str` _(internal)_ — Validate an edge-mode string, failing loudly on an unknown value.
- `class Person` — A C4 actor — someone who uses the system (System Context level).
- `class External` — An external software system the system depends on.
- `class Container` — A deployable unit inside the system (Container level).
- `class Component` — A named component and the module prefixes that constitute it.
- `class Relationship` — A human-declared relationship between two model elements.
- `class RenderConfig` — Consumer-tunable knobs for the offline HTML view (``[tool.forge.c4.render]``).
- `class C4Config` — The human-authored ``[tool.forge.c4]`` model skeleton.
- `class _IdMaps` _(internal)_ — Maps display names to unique DSL-safe identifiers.
- `class _IdAllocator` _(internal)_ — Allocates unique, DSL-safe identifiers from display names.
  - `allocate(self, name: str, fallback: str) -> str` — Return a unique identifier derived from *name*.
- `_safe_out_path(root: Path, relpath: str) -> Path` _(internal)_ — Resolve *relpath* under *root*, rejecting paths that escape the repo.
- `_slug(name: str) -> str` _(internal)_ — Slugify *name* into a DSL-safe identifier fragment.
- `_q(text: str) -> str` _(internal)_ — Quote *text* as a Structurizr DSL string literal.
- `_coerce_list(raw: object) -> list[dict]` _(internal)_ — Return *raw* as a list of dicts, tolerating a single table.
- `_validated_tags(entry: dict) -> tuple[str, ...]` _(internal)_ — Return *entry*'s tags, refusing any that cannot be a CSS class.
- `_visibility_fields(entry: dict) -> dict` _(internal)_ — Extract the shared ``active`` / ``hidden`` / ``tags`` flags.
- `_bandable_fields(entry: dict) -> dict` _(internal)_ — Build the shared flags plus the band, for an element that is banded.
- `_reject_group(entry: dict, kind: str) -> None` _(internal)_ — Refuse a band on an element no renderer bands.
- `_external_fields(entry: dict) -> dict` _(internal)_ — Build the :class:`External` keyword args, applying ``owned`` semantics.
- `_parse_components(section: dict) -> tuple[Component, ...]` _(internal)_ — Parse components from rich ``[[component]]`` tables + the simple map.
- `_validate_component_containers(components: tuple[Component, ...], containers: tuple[Container, ...]) -> None` _(internal)_ — Fail loudly on a duplicate container name or an undeclared reference.
- `_parse_render_config(section: dict) -> RenderConfig` _(internal)_ — Build the HTML :class:`RenderConfig` from the model's ``render`` table.
- `load_c4_config(root: Path) -> C4Config | None` — Load the C4 model skeleton for the repo.
- `_validate_required_relationships(relationships: tuple[Relationship, ...], components: tuple[Component, ...]) -> None` _(internal)_ — Reject a ``required`` relationship the import graph cannot answer.
- `_visible_config(config: C4Config, edges: set[tuple[str, str]], *, include_tags: tuple[str, ...] = (), exclude_tags: tuple[str, ...] = ()) -> tuple[C4Config, set[tuple[str, str]]]` _(internal)_ — Drop deactivated / tag-filtered elements and their dangling edges.
- `assign_components(modules: list[str], components: tuple[Component, ...]) -> tuple[dict[str, str], list[str]]` — Map each module to a component by longest-prefix match.
- `derive_component_edges(graph: dict[str, set[str]], assigned: dict[str, str]) -> set[tuple[str, str]]` — Collapse module-level import edges to component-level edges.
- `_resolve_endpoint(name: str, ids: _IdMaps, system: str) -> str | None` _(internal)_ — Resolve a relationship endpoint name to its DSL/Mermaid identifier.
- `_externals_with_declared_incoming(config: C4Config) -> set[str]` _(internal)_ — Return external names that are the destination of a declared edge.
- `_declared_edges(config: C4Config, ids: _IdMaps) -> list[tuple[str, str, str]]` _(internal)_ — Resolve each declared relationship to a rendered ``(src, dst, label)``.
- `_person_node(target: str, ids: _IdMaps, *, fallback: str) -> str` _(internal)_ — Resolve a person's relationship target to a rendered node id.
- `_warn_unknown_relationships(config: C4Config, ids: _IdMaps) -> None` _(internal)_ — Warn for [[relationship]] endpoints naming no declared element.
- `render_dsl(config: C4Config, edges: set[tuple[str, str]]) -> str` — Render the full Structurizr DSL workspace text.
- `_render_model(config: C4Config, ids: _IdMaps) -> list[str]` _(internal)_ — Render the ``model`` block's element declarations.
- `_components_for_container(config: C4Config, container: Container, idx: int) -> list[Component]` _(internal)_ — Return the components owned by *container*, in declaration order.
- `_component_description(component: Component) -> str` _(internal)_ — Return a component's box description for C4 rendering.
- `_render_relationships(config: C4Config, ids: _IdMaps, edges: set[tuple[str, str]]) -> list[str]` _(internal)_ — Render the relationship statements of the ``model`` block.
- `_render_views(config: C4Config, sys_id: str, container_ids: dict[str, str]) -> list[str]` _(internal)_ — Render the ``views`` block.
- `class BuiltModel` — Everything one model build produces, for every consumer of it.
- `build_model(root: Path, roots: list[Path]) -> BuiltModel | None` — Assemble the C4 model: config, edges, module assignment and import graph.
- `generate(root: Path, roots: list[Path]) -> tuple[str, list[str]] | None` — Build the DSL text and unmatched-module list for the repo.
- `_m(text: str) -> str` _(internal)_ — Escape label *text* for safe embedding in a Mermaid node label.
- `_external_node_line(node_id: str, ext: External, *, indent: str = '    ', markdown: bool = False) -> str` _(internal)_ — Render the flat ``[[...]]`` node line for one external system.
- `render_mermaid(config: C4Config, edges: set[tuple[str, str]]) -> str` — Render the model as a Mermaid flowchart (offline-renderable).
- `_palette_lines(config: C4Config, *, person_ids: dict[str, str] | None = None, external_ids: dict[str, str] | None = None, container_ids: dict[str, str] | None = None, component_ids: dict[str, str] | None = None) -> list[str]` _(internal)_ — Emit the tag palette for whichever elements a view actually rendered.
- `_tag_classdef_lines(config: C4Config) -> list[str]` _(internal)_ — Emit a ``classDef`` for each reserved tag the model actually uses.
- `_tag_class_lines(config: C4Config, ids: dict[str, dict[str, str]]) -> list[str]` _(internal)_ — Emit Mermaid ``class`` assignments carrying each element's tags.
- `_wrapped_description(description: str) -> list[str]` _(internal)_ — Split *description* into display lines short enough to read in a box.
- `_wrapped_edge(description: str) -> str` _(internal)_ — Return a relationship label with its text wrapped for the diagram.
- `_mermaid_box(name: str, technology: str, description: str, *, markdown: bool = False) -> str` _(internal)_ — Build a multi-line Mermaid box label: bold name, technology, description.
- `_mermaid_edges(config: C4Config, ids: dict[str, dict[str, str]], edges: set[tuple[str, str]]) -> list[str]` _(internal)_ — Render the Mermaid relationship lines.
- `_actors_subgraph(config: C4Config, person_ids: dict[str, str], alloc: _IdAllocator) -> list[str]` _(internal)_ — Wrap the person nodes in a top-level ``Actors`` subgraph block.
- `_render_mermaid_system_context(config: C4Config) -> str` _(internal)_ — Render the System Context view: persons, the system, external systems.
- `_component_owner(config: C4Config) -> dict[str, str]` _(internal)_ — Map each component name to the display name of its owning container.
- `_derive_container_edges(config: C4Config, edges: set[tuple[str, str]], *, include_derived: bool = True) -> set[tuple[str, str]]` _(internal)_ — Collapse component-level edges to cross-container pairs.
- `_container_level_maps(config: C4Config, *, sys_id: str, person_ids: dict[str, str], external_ids: dict[str, str], container_ids: dict[str, str]) -> _IdMaps` _(internal)_ — Build id maps that resolve every endpoint to its Container-view node.
- `_container_view_declared(config: C4Config, ids: _IdMaps) -> tuple[list[str], set[str]]` _(internal)_ — Render Container-view declared edges and the externals they target.
- `_banded_lines(elements: list[_T], line_for: Callable[[_T], str], alloc: _IdAllocator, *, base_indent: str) -> list[str]` _(internal)_ — Wrap elements sharing a ``group`` in labelled band subgraphs.
- `_render_mermaid_containers(config: C4Config, container_edges: set[tuple[str, str]]) -> str` _(internal)_ — Render the Container view: containers inside the system boundary.
- `_component_view_peripherals(config: C4Config, names: set[str], component_ids: dict[str, str], alloc: _IdAllocator) -> tuple[list[str], list[str]]` _(internal)_ — Render external/person peripherals + edges for one container's view.
- `_render_mermaid_components_for(config: C4Config, container: Container, idx: int, edges: set[tuple[str, str]], *, include_derived: bool = True) -> str` _(internal)_ — Render one container's Component view: its components and their edges.
- `_mermaid_elk_options(render: RenderConfig) -> dict[str, object]` _(internal)_ — Build the elk sub-dict for mermaid.initialize (see _mermaid_init_options).
- `_mermaid_root_options(render: RenderConfig, *, flowchart: dict[str, object], elk: dict[str, object]) -> dict[str, object]` _(internal)_ — Build the root sub-dict for mermaid.initialize (see _mermaid_init_options).
- `_embed_json(obj: object) -> str` _(internal)_ — Serialize ``obj`` to JSON safe to embed inside an inline ``<script>``.
- `_mermaid_init_options(render: RenderConfig, *, layout_var: str) -> str` _(internal)_ — Build the ``mermaid.initialize(...)`` options object for the HTML view.
- `_pdf_page_geometry(render: RenderConfig) -> tuple[int, int, float, int, int]` _(internal)_ — Resolve the print page box + printable pixel area from the PDF config.
- `_print_page_css(render: RenderConfig) -> str` _(internal)_ — Build the ``@page`` + ``@media print`` rules for the PDF layout.
- `_html_interaction_css() -> str` _(internal)_ — Return the inline CSS for the hover-highlight focus state.
- `_html_interaction_script() -> str` _(internal)_ — Return the inline JS wiring hover-highlight + click-to-open-tab interactivity.
- `_edge_endpoints(mermaid_text: str) -> list[list[str]]` _(internal)_ — Extract the ordered ``[source_id, target_id]`` pairs from a view's source.
- `_elk_loader_js(requested_layout: str) -> str` _(internal)_ — Return the JS that seeds ``c4layout`` and registers the vendored ELK loader.
- `render_html(config: C4Config, views: list[tuple[str, str]]) -> str` — Wrap the C4 views in a self-contained, offline, tabbed HTML page.
- `_copy_vendored_mermaid(dest_dir: Path) -> None` _(internal)_ — Write the vendored Mermaid + ELK-layout bundles next to an emitted HTML.
- `_warn_unmatched(unmatched: list[str]) -> None` _(internal)_ — Log a coverage warning naming modules in no component.
- `_dead_prefixes(components: tuple[Component, ...], modules: list[str]) -> list[tuple[str, str]]` _(internal)_ — Find declared component prefixes that match zero discovered modules.
- `_check_strict_coverage(config: C4Config, modules: list[str], unmatched: list[str]) -> int` _(internal)_ — Fail ``--check`` on incomplete or dead component coverage.
- `_check_required_relationships(built: BuiltModel) -> int` _(internal)_ — Fail ``--check`` on a ``required`` relationship the imports do not back.
- `_readme_block_body(views: list[tuple[str, str]]) -> str` _(internal)_ — Render what sits between the README C4 markers.
- `render_readme_block(views: list[tuple[str, str]]) -> str` — Render the managed README block embedding one diagram per C4 level.
- `_readme_path(root: Path, config: C4Config) -> Path` _(internal)_ — Return the configured README path under *root*.
- `sync_readme(root: Path, config: C4Config, views: list[tuple[str, str]], *, check: bool) -> int` — Write or verify the managed C4 block inside the configured README.
- `_emit_mermaid(root: Path, config: C4Config, edges: set[tuple[str, str]], output: str | None) -> int` _(internal)_ — Print or write the canonical Mermaid source.
- `_route_view(config: C4Config, edges: set[tuple[str, str]], focus: str) -> str | None` _(internal)_ — Render a component graph scoped to one element and its direct neighbours.
- `_build_views(config: C4Config, edges: set[tuple[str, str]], *, canonical: bool = False) -> list[tuple[str, str]]` _(internal)_ — Build the ``(view label, Mermaid source)`` pairs for the levelled outputs.
- `_render_view_pdf_html(config: C4Config, label: str, mermaid_src: str) -> str` _(internal)_ — Build a minimal single-view HTML that self-sizes its ``@page`` to the diagram.
- `_find_pdf_merger() -> str | None` _(internal)_ — Locate a PDF concatenation tool for stitching the per-view PDFs.
- `_merge_pdfs(merger: str, parts: list[Path], out_path: Path) -> None` _(internal)_ — Concatenate *parts* into *out_path* with the detected *merger*.
- `_render_pdf_per_view(browser: str, merger: str, config: C4Config, views: list[tuple[str, str]], out_path: Path) -> None` _(internal)_ — Print each view to its own tight single-page PDF, then merge them.
- `_render_pdf_single_doc(browser: str, config: C4Config, views: list[tuple[str, str]], out_path: Path) -> None` _(internal)_ — Print the whole tabbed HTML to a PDF in one browser pass.
- `_emit_html(root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace) -> int` _(internal)_ — Write or verify the offline HTML view (+ vendored Mermaid sidecar).
- `_find_headless_browser() -> str | None` _(internal)_ — Locate an installed Chromium-family browser for headless PDF printing.
- `_headless_base_cmd(browser: str) -> list[str]` _(internal)_ — Return the argv prefix shared by the PDF-print and SVG-dump backends.
- `_print_html_to_pdf(browser: str, html_path: Path, pdf_path: Path) -> None` _(internal)_ — Drive *browser* headlessly to print *html_path* to *pdf_path*.
- `_emit_pdf(root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace) -> int` _(internal)_ — Render the C4 views to a vector PDF via a headless browser.
- `_render_view_svg_html(config: C4Config, label: str, mermaid_src: str) -> str` _(internal)_ — Build a single-view HTML that emits its rendered SVG as serialized XML.
- `_extract_svg(dom: str) -> str | None` _(internal)_ — Pull the serialized SVG XML back out of the dumped page DOM.
- `_render_view_svg(browser: str, html_path: Path) -> str | None` _(internal)_ — Drive *browser* headlessly to render one view's HTML and return its SVG.
- `_svg_view_path(base: Path, label: str) -> Path` _(internal)_ — Return the per-view SVG file path for *label* next to *base*.
- `_report_svg_outcome(browser: str, written: list[str], failed: list[str]) -> int` _(internal)_ — Log the SVG run's result and map it to an exit code.
- `_emit_svg(root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace) -> int` _(internal)_ — Render each C4 view to its own standalone vector SVG via a headless browser.
- `_emit_dsl(root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace) -> int` _(internal)_ — Write or verify the canonical DSL artifact and the README C4 block.
- `main() -> int` — Generate or verify the C4 artifacts (DSL + README block, or HTML).
- `_parse_args() -> argparse.Namespace` _(internal)_ — Parse the ``forge-gen-c4`` command-line arguments.
- `_resolve_roots(root: Path, explicit: list[str] | None) -> list[Path]` _(internal)_ — Resolve the source roots to scan for the import graph.

## `forge.gen_cli_reference`

> _Generate the forge CLI reference doc from each console script's ``--help``._

- `class CliEntry` — A single forge console-script CLI.
- `class RenderedReference` — The rendered CLI reference, and the CLIs whose help was unavailable.
- `_declared_script_names(root: Path) -> set[str] | None` _(internal)_ — Declared ``[project.scripts]`` names when *root* is the forge repo.
- `discover_clis(distribution: str = DISTRIBUTION) -> list[CliEntry]` — Discover the console-script CLIs shipped by a distribution.
- `capture_help(entry: CliEntry) -> str | None` — Capture the ``--help`` output of a single CLI.
- `render_reference(entries: list[CliEntry]) -> RenderedReference` — Render the full CLI reference markdown document.
- `main() -> int` — Generate or verify the forge CLI reference doc.

## `forge.gen_commit_types`

> _Generate the conventional-commit alternation in ``check_commit_format.sh``._

- `_alternation() -> str` _(internal)_ — Render ``CONVENTIONAL_COMMIT_TYPES`` as a `|`-joined regex alternation.
- `_expected_line() -> str` _(internal)_ — Return the canonical ``CONVENTIONAL_TYPES='...'`` shell line.
- `_rewrite(content: str) -> str` _(internal)_ — Return *content* with the managed block updated to the canonical line.
- `main() -> int` — Entry point for ``forge-gen-commit-types``.

## `forge.gen_common`

> _Shared helpers for forge's generated-doc CLIs._

- `config_region_markers(group: str) -> tuple[str, str]` — Return the start/end markers for a named config-doc region.
- `replace_region(text: str, start: str, end: str, body: str) -> str | None` — Replace what lies between the *start* and *end* markers in *text*.
- `check_doc_drift(root: Path, doc_relpath: str, generated: str, regen_cmd: str) -> int` — Compare freshly generated content against a committed doc.

## `forge.gen_config_doc`

> _Generate the key tables in ``forge-docs/configuration.md``._

- `_toml_literal(value: object) -> str` _(internal)_ — Return *value* spelled as it would be written in TOML.
- `_render_default(default: object) -> str` _(internal)_ — Return *default* as a table cell.
- `_escape_cell(text: str) -> str` _(internal)_ — Return *text* safe to place in a markdown table cell.
- `render_table() -> str` — Render every config key and its default as a markdown table.
- `render_group_table(group: str) -> str` — Render one key group's reference table for its generated region.
- `main() -> int` — Entry point for ``forge-gen-config-doc``.

## `forge.gen_vibe_agents`

> _Generate .agents/skills/ from skills/ and update references for Vibe._

- `flatten_vibe_instructions(repo_root: Path) -> str | None` — Compose the flattened instruction file as this harness needs it.
- `_update_skill_content(content: str) -> str` _(internal)_ — Update skill content to use Vibe-compatible references.
- `prune_stale_generated(dir_path: Path, *, prefix: str = AGENT_NAME_PREFIX, dry_run: bool = False) -> list[str]` — Remove entries in a forge-generated directory whose name lacks *prefix*.
- `_copy_skills(src_dir: Path, dest_dir: Path) -> tuple[int, list[str]]` _(internal)_ — Copy skills from skills/ to .agents/skills/ with updates.
- `_check_file_references(file_path: Path) -> list[str]` _(internal)_ — Check a single file for references.
- `_check_agent_references(src_dir: Path) -> list[str]` _(internal)_ — Check for forge:<agent> and CLAUDE.md references in skills and agents.
- `generate_vibe_agents(repo_root: Path | None = None, *, check_mode: bool = False) -> tuple[int, list[str], list[str]]` — Generate .agents/skills/ from skills/.
- `publish_skills(repo_root: Path | None = None, *, check_mode: bool = False) -> int` — Publish skills to .agents/skills/.
- `main() -> int` — CLI entry point for forge-gen-vibe-agents.

## `forge.gen_vibe_hooks`

> _Generate Vibe's hook config from forge's canonical hook wiring._

- `class _EventContext` _(internal)_ — Translation context shared by all matcher groups of one Claude event.
- `_get_hook_name(command: str) -> str` _(internal)_ — Extract the hook script name from a command path.
- `_is_unenforced_hook(command: str) -> bool` _(internal)_ — Check if a hook is explicitly unenforced in Vibe.
- `_is_agent_matcher(matcher_name: str) -> bool` _(internal)_ — Check whether a Claude matcher is an agent-name regex.
- `_iter_matcher_groups(event_config: list) -> Iterator[tuple[str | None, list]]` _(internal)_ — Yield ``(matcher, hooks)`` per matcher config in an event config list.
- `_unenforced_label(claude_event: str, matcher: str | None, hook_name: str) -> str` _(internal)_ — Format the report label for a hook with no Vibe enforcement.
- `_translate_matcher_group(claude_event: str, matcher: str | None, hooks: list, ctx: _EventContext) -> tuple[list[dict], list[str]]` _(internal)_ — Translate one matcher group's hooks to Vibe entries.
- `_translate_hooks_to_vibe(hooks: dict, plugin_root: Path, repo_root: Path) -> tuple[list[dict], list[str]]` _(internal)_ — Translate Claude Code hooks to Vibe hooks.toml entries.
- `_group_hooks_by_event_and_match(hooks: list[dict]) -> dict[str, dict[str, list[dict]]]` _(internal)_ — Group hook entries by event and match for TOML structure.
- `_generate_hooks_toml(grouped_hooks: dict[str, dict[str, list[dict]]]) -> str` _(internal)_ — Generate the TOML content for .vibe/hooks.toml.
- `_load_extra_vibe_hooks(hooks_base: Path) -> list[dict]` _(internal)_ — Load the shipped Vibe-only extra hooks table.
- `generate_vibe_hooks(repo_root: Path | None = None) -> tuple[str, list[str], list[str]]` — Generate Vibe's hook config from forge's canonical hook wiring.
- `write_vibe_hooks(repo_root: Path | None = None, *, check_mode: bool = False) -> int` — Generate and write .vibe/hooks.toml.
- `verify_existing_hooks(repo_root: Path | None = None) -> int` — Verify an existing .vibe/hooks.toml has strict=true on blocking entries.
- `main() -> int` — CLI entry point for forge-gen-vibe-hooks.

## `forge.gh_comments`

> _Shared GitHub comment plumbing for forge's PR-comment CLIs._

- `_normalise(text: str) -> str` _(internal)_ — Return *text* folded for matching: marks and invisibles dropped, lowercased.
- `class ValidationError` — Raised when PR-comment content fails a FOUNDATION rule.
- `_cites_repo_file(token: str) -> bool` _(internal)_ — Return whether *token* is shaped like a repo path forge mandates.
- `_strip_token(raw: str) -> str` _(internal)_ — Shed quotes from both ends and sentence punctuation from the right.
- `_is_citation(token: str) -> bool` _(internal)_ — Return whether *token* cites a repo file, suffixes allowed.
- `_forge_cli_names() -> frozenset[str]` _(internal)_ — Return the console-script names the installed forge declares.
- `_names_forge_tool(word: str) -> bool` _(internal)_ — Return whether *word* names forge itself, a forge CLI, or a forge module.
- `_phrase_hit(blob: str) -> str | None` _(internal)_ — Return the attribution phrase found in lowercased *blob*, if any.
- `_outside_closed_fences(blob: str) -> str` _(internal)_ — Return *blob* without its CLOSED fenced blocks.
- `_vendor_hit(blob: str) -> tuple[str, str] | None` _(internal)_ — Return ``(vendor, token)`` for the first bare vendor mention in *blob*.
- `_names_forge_cli(token: str) -> bool` _(internal)_ — Return whether *token* is one of forge's own console scripts.
- `attribution_phrase(text: str) -> str | None` — Return the AI-credit phrase in *text*, ignoring bare vendor names.
- `validate_no_ai_attribution(text: str, *, exempt_fenced_vendor_tokens: bool = False) -> None` — Reject Claude / AI attribution per FOUNDATION §2.
- `parse_paged_json(raw: str, *, strict: bool = False) -> list[Any]` — Flatten ``gh api --paginate --jq '[...]'`` output into one list.
- `list_marker_comments(pr_number: int, marker: str, *, anchored: bool = False) -> list[dict[str, object]] | None` — Return this identity's comments on *pr_number* carrying *marker*, oldest first.
- `list_review_comments(pr_number: int) -> list[dict[str, object]] | None` — Return every review comment on *pr_number*, from every page, oldest first.
- `post_new_comment(pr_number: int, body: str) -> int` — Post *body* as a new comment on PR ``pr_number``.
- `post_issue_comment(number: int, body: str) -> str | None` — Post *body* as a new comment on issue *number*; return its URL.
- `delete_comment(comment_id: int) -> bool` — Delete one issue comment by id.
- `patch_comment(comment_id: int, body: str) -> bool` — Replace one issue comment's body in place.

## `forge.git_utils`

> _Shared git utilities for verification scripts._

- `repo_root() -> Path` — Return the git repo root for the current working directory.
- `configure_cli_logging() -> None` — Apply forge's canonical CLI logging setup.
- `emit(msg: str) -> None` — Write *msg* to stdout with a trailing newline.
- `pad_semver(text: str) -> tuple[int, int, int] | None` — Return *text* as a three-part version, padding what it omits.
- `parse_semver(version: str) -> tuple[int, int, int] | None` — Parse the leading ``X.Y.Z`` (optional ``v`` prefix) of a version string.
- `release_of(version: str | None) -> str | None` — *version* as the release ``X.Y.Z`` it belongs to; ``None`` if none.
- `next_version(latest_tag: str | None, bump: str) -> str` — Return the ``vX.Y.Z`` tag that follows *latest_tag* for a semver *bump*.
- `latest_v_tag(root: Path) -> str | None` — Return the highest ``v*`` git tag by semver sort, or ``None`` if none.
- `v_tags(root: Path, *, reachable_from: str | None = None, release_shape: bool = False) -> list[str]` — Return every ``v*`` git tag, highest semver first.
- `tag_commit_date(root: Path, tag: str) -> str` — Return the ``YYYY-MM-DD`` committer date of the commit *tag* points at.
- `fetch_tags_best_effort(repo_root: Path, *, timeout: int = 10) -> list[str]` — Refresh local tags from ``origin``, reporting degradations as notes.
- `forge_install_command(extra: str | None = None) -> str` — Format the consumer-valid install command for forge-scripts.
- `missing_dependency_hint(package: str, *, extra: str | None = None) -> str` — Format a user-facing hint for a missing dependency.
- `_abort_missing_cli(name: str, *, caller: str | None, line: str, where: str) -> None` _(internal)_ — Write the shared missing-CLI diagnostic and exit 2 (config error).
- `console_script_modules(distribution: str = FORGE_DIST_NAME) -> dict[str, str] | None` — Map an installed distribution's console-script names to their modules.
- `forge_cli_argv(name: str, *, caller: str | None = None) -> list[str]` — Return argv that runs forge CLI *name* from the running installation.
- `resolve_cli(name: str) -> str | None` — Return the path of tool *name*, preferring the running env's own binary.
- `require_cli(name: str, *, caller: str | None = None, extra: str | None = None, hint: str | None = None) -> None` — Abort with a clear install hint if *name* isn't resolvable.
- `code_health_dir(repo_root: Path) -> Path` — Return the directory forge writes and reads its step logs in.
- `forge_cache_dir() -> Path` — Return the per-user directory forge keeps machine-wide caches in.
- `forge_data_dir() -> Path` — Return the per-user directory forge keeps machine-wide lasting data in.
- `github_slug(root: Path) -> str | None` — Return ``owner/repo`` from the ``origin`` remote, or ``None``.
- `write_step_log(repo_root: Path, name: str, output: str) -> Path` — Write *output* to ``code_health/<name>.log`` under *repo_root*.
- `capturing_to_step_log(repo_root: Path, name: str) -> Iterator[None]` — Tee root-logger output into ``code_health/<name>.log`` for the block.
- `gh_api(*args: str, timeout: int = GH_TIMEOUT_S) -> str | None` — Run ``gh api`` with *args* and return stripped stdout, or ``None``.
- `own_login() -> str | None` — Return the GitHub login ``gh`` is authenticated as, once per process.
- `_run_git(*args: str, cwd: Path | None = None) -> str` _(internal)_ — Run git with *args* in *cwd*; return stripped stdout, or ``""`` on failure.
- `network_git_env(cwd: Path | None) -> dict[str, str]` — Return the variables a git call that reaches a remote runs with.
- `_log_git_timeout(args: tuple[str, ...], timeout: float | None) -> None` _(internal)_ — Log the one-line ``git <verb> timed out`` notice, without a traceback.
- `run_git(*args: str, cwd: Path | None = None, check: bool = True, log_errors: bool = True, env: Mapping[str, str] | None = None, timeout: float | None = None) -> str` — Run ``git`` with *args* in *cwd* and return stripped stdout.
- `file_at_ref(repo_root: Path, ref: str, relpath: str) -> str | None` — Return *relpath*'s content at *ref*, or ``None`` when git cannot answer.
- `file_patch(repo_root: Path, base: str, head: str, relpath: str) -> str` — Return one file's zero-context diff between two revisions, line ends intact.
- `_fallback_identity_args(repo_root: Path) -> list[str]` _(internal)_ — Return ``-c`` identity flags when git has no usable committer identity.
- `create_annotated_tag(repo_root: Path, tag: str, *, commit: str = 'HEAD', force: bool = False) -> None` — Create annotated *tag* at *commit*, surviving identity-less runners.
- `wrap_in_code_fence(text: str) -> str` — Return *text* inside a markdown code fence it cannot close.
- `run_gate_evidence(repo_root: Path, gates: str, *, success_headline: str, failure_headline: str, section_title: str) -> tuple[bool, str]` — Run ``forge-precommit --only`` gates and format PR-body evidence.
- `find_open_pr_by_head_prefix(repo_root: Path, prefix: str) -> str | None` — Return the URL of an open PR whose head branch starts with *prefix*.
- `class GhLookupError` — A ``gh`` listing could not be read; fail-closed callers refuse on this.
- `find_open_pr_by_head(repo_root: Path, head: str) -> str | None` — Return the URL of the open PR whose head branch is exactly *head*.
- `create_commit(repo_root: Path, message: str, *, env: Mapping[str, str] | None = None) -> None` — Commit the staged index, surviving identity-less runners.
- `resolve_current_branch(repo_root: Path) -> tuple[str, str] | None` — Return the current branch name and where it came from, or ``None``.
- `ref_exists(repo_root: Path, ref: str) -> bool` — Return whether *ref* resolves to a commit in the repo.
- `git_path(repo_root: Path, rel: str) -> Path | None` — Return where git keeps *rel* for the checkout at *repo_root*.
- `merge_in_progress(repo_root: Path) -> bool` — Return whether *repo_root* has an in-progress (uncommitted) merge.
- `unmerged_paths(repo_root: Path) -> list[str]` — Return the repo-relative paths currently in an unmerged index state.
- `fetch_quietly(repo_root: Path, remote: str, refspec: str) -> bool` — Fetch *refspec* from *remote* without ever prompting for credentials.
- `tag_on_remote(repo_root: Path, tag: str) -> bool | None` — Ask ``origin`` whether it holds *tag*, never prompting or hanging.
- `_is_git_env_override(name: str) -> bool` _(internal)_ — Return whether *name* overrides git's config or repository per process.
- `git_env_overrides_removed() -> Iterator[None]` — Run the body with git's per-process environment overrides removed.
- `class PushResult` — The outcome of a push through one of this module's push seams.
- `_refuse_dash_or_plus(remote: str, ref: str, kind: str) -> PushResult | None` _(internal)_ — Return a refusal when *remote* or *ref* could parse as more than a name.
- `_push_refspec(repo_root: Path, remote: str, refspec: str, *, set_upstream: bool = False, lease: str | None = None) -> PushResult` _(internal)_ — Push one fully qualified *refspec* without ever prompting or hanging.
- `push_branch(repo_root: Path, branch: str, *, set_upstream: bool = False, remote: str = 'origin') -> PushResult` — Push *branch* to *remote* without ever prompting or hanging.
- `push_tag(repo_root: Path, tag: str, *, remote: str = 'origin') -> PushResult` — Push *tag* to *remote* without ever prompting or hanging.
- `_refuse_delete_target(branch: str, expected_sha: str, base_branch: str) -> PushResult | None` _(internal)_ — Return a refusal when *branch* / *expected_sha* are not a safe delete target.
- `delete_remote_branch(repo_root: Path, branch: str, *, expected_sha: str, base_branch: str, remote: str = 'origin') -> PushResult` — Delete *branch* on *remote* only if it still points at *expected_sha*.
- `behind_ahead(repo_root: Path, base_ref: str) -> tuple[int, int] | None` — Return how many commits HEAD is behind and ahead of *base_ref*.
- `merge_tree_clean(repo_root: Path, left: str, right: str) -> bool | None` — Return whether merging *left* and *right* would be free of conflicts.
- `unpushed_commit_count(repo_root: Path) -> int | None` — Return how many commits HEAD holds that its upstream does not.
- `staged_unstaged_paths(repo_root: Path) -> tuple[list[str], list[str]] | None` — Split the working tree's changed paths into staged and unstaged.
- `class BaseSync` — Whether a PR's branch can merge into its base as it stands.
  - `summary(self) -> str` — One token naming every problem, or ``clean``.
- `base_sync(mergeable: str, behind: int | None) -> BaseSync` — Read GitHub's ``mergeable`` value and a behind-base count together.
- `has_conflict_markers(text: str) -> bool` — Return whether *text* contains unresolved git conflict markers.
- `file_has_conflict_markers(path: Path) -> bool` — Return whether the file at *path* holds unresolved conflict markers.
- `resolve_base_branch_ref(root: Path | None, base_branch: str) -> str | None` — Return the ref diff-scoped checks should compare against, origin-first.
- `_open_pr_base_branch(root: Path) -> str | None` _(internal)_ — Return the base branch of the open PR for the checked-out branch, if any.
- `resolve_pr_base_ref(root: Path | None, base_branch: str, *, base_override: str | None = None) -> str | None` — Return the ref this branch's PR actually lands on, falling back to the base.
- `merge_base_with_head(root: Path | None, base_branch: str) -> str` — Return the merge-base SHA of ``HEAD`` and the resolved base ref.
- `fork_point_time(root: Path | None, base_branch: str) -> int | None` — Return when this branch left its base: the merge-base's commit time.
- `get_tree_sha(repo_root: Path, ref: str) -> str | None` — Return the git **tree** SHA of *ref*, or ``None`` when unresolvable.
- `write_tree(repo_root: Path) -> str | None` — Return the tree SHA of the current **index** via ``git write-tree``.
- `_stamp_excluded_paths(repo_root: Path) -> list[str]` _(internal)_ — Return the repo-relative log directories a tree stamp leaves out.
- `working_tree_sha(repo_root: Path) -> str | None` — Return the tree SHA of the working tree as ``git add -A`` would commit it.
- `index_sha(repo_root: Path) -> str | None` — Return the tree SHA of the current index — the staged content only.
- `_tree_without_logs(repo_root: Path, populate: tuple[str, ...], *, source_index: Path | None) -> str | None` _(internal)_ — Write a tree from a scratch index with ``code_health/`` removed.
- `build_stamp(tree: str | None, head: str, *, dirty: bool, now: datetime, index: str | None = None) -> str` — Render the ``# produced-at:`` first line of a ``code_health/`` log.
- `produced_at_stamp(repo_root: Path) -> str` — Return the stamp line for a log produced now against *repo_root*.
- `log_freshness(log_path: Path, current_tree: str | None, *, current_index: str | None = None, require_index: bool = False) -> LogFreshness` — Judge whether *log_path* was produced against *current_tree*.
- `_filter_paths(files: list[str], *, suffix: str, prefix: str | tuple[str, ...] | None) -> list[str]` _(internal)_ — Keep the paths ending in *suffix* and, when given, starting with *prefix*.
- `git_z_names(cwd: Path | None, *argv: str, check: bool = False) -> list[str]` — Return the paths a NUL-separated (``-z``) git listing names, verbatim.
- `diff_names_z(cwd: Path | None, *diff_args: str, check: bool = False) -> list[str]` — Return the paths ``git diff --name-only`` reports, named exactly.
- `is_ancestor(root: Path | None, ancestor_ref: str, descendant_ref: str) -> bool` — Return whether *ancestor_ref* is an ancestor of *descendant_ref*.
- `added_or_moved_files(*, repo_root: Path | None = None, base_branch: str = 'main', suffix: str = '.py') -> list[str]` — Return files ADDED or RENAMED vs the base branch (``--diff-filter=AR``).
- `get_modified_files(*, suffix: str = '.py', prefix: str | tuple[str, ...] | None = None, repo_root: Path | None = None, base_branch: str = 'main', include_unstaged: bool = True) -> list[str]` — Files changed vs the base branch: branch commits, staged, optionally unstaged.
- `get_tracked_files(*, suffix: str = '.py', prefix: str | tuple[str, ...] | None = None, repo_root: Path | None = None) -> list[str]` — Get all git-tracked files matching the suffix/prefix filters.
- `get_untracked_files(*, suffix: str = '.py', prefix: str | tuple[str, ...] | None = None, repo_root: Path | None = None) -> list[str]` — Get untracked, non-gitignored files matching the suffix/prefix filters.
- `path_escapes_repo(repo_root: Path, path: str) -> bool` — Return True if *path* resolves outside *repo_root*.
- `stage_modified_paths(repo_root: Path, pathspecs: list[str]) -> list[str]` — ``git add`` tracked files modified within *pathspecs*.
- `class TagLookup` — What the remote said about one release tag.
- `resolve_commit(version: str) -> TagLookup` — Ask the remote which commit release tag ``v<version>`` points at.

## `forge.hook_dispatch`

> _Hook dispatcher CLI for agent harnesses._

- `class _DispatchDenyError` _(internal)_ — Control-flow exception carrying a deny reason to the verdict emitter.
- `_deny_json(reason: str) -> str` _(internal)_ — Create a Vibe-compatible deny JSON verdict.
- `_read_stdin_bytes() -> bytes` _(internal)_ — Read all bytes from stdin.
- `_validate_payload(payload_bytes: bytes) -> dict | None` _(internal)_ — Validate stdin contains parseable JSON.
- `_get_roster_path(harness_name: str) -> Path` _(internal)_ — Resolve the roster sidecar path for a harness.
- `_load_roster(roster_path: Path) -> dict` _(internal)_ — Load the guard roster from the sidecar file.
- `_validate_guard_commands(roster: dict, roster_path: Path) -> None` _(internal)_ — Ensure every roster guard command resolves under the project root.
- `_resolve_guards(roster: dict, event: str, claude_matcher: str | None = None) -> list[dict]` _(internal)_ — Resolve the ordered guard list for an event and optional matcher.
- `_get_claude_project_dir(payload: dict, roster: dict) -> str` _(internal)_ — Extract CLAUDE_PROJECT_DIR from payload or roster.
- `_run_guard(guard: dict, payload_bytes: bytes, project_dir: str, timeout: float) -> tuple[bool, str]` _(internal)_ — Run a single guard script and return its verdict.
- `_claude_matcher_for_payload(payload: dict, harness_name: str) -> str | None` _(internal)_ — Map the payload's tool_name to a Claude matcher via the profile.
- `_parse_payload_or_deny(payload_bytes: bytes) -> dict` _(internal)_ — Parse stdin bytes into a payload dict, denying on any bad input.
- `_load_roster_or_deny(harness_name: str, roster_path: Path | None) -> tuple[dict, Path]` _(internal)_ — Load the roster sidecar, denying when it is missing or malformed.
- `_require_tool_input(payload: dict, event: str, vibe_matcher: str | None) -> None` _(internal)_ — Deny payloads whose tool_input shape cannot reach the guards safely.
- `_resolve_claude_matcher(payload: dict, harness_name: str, vibe_matcher: str | None) -> str | None` _(internal)_ — Translate the Vibe matcher or the payload's tool_name to a Claude matcher.
- `_prepare_guards(harness_name: str, event: str, payload_bytes: bytes, roster_path: Path | None, vibe_matcher: str | None = None) -> tuple[list[dict], str]` _(internal)_ — Validate the payload and resolve the guard list for an event.
- `dispatch(harness_name: str, event: str, payload_bytes: bytes, roster_path: Path | None = None, vibe_matcher: str | None = None) -> tuple[int, str]` — Dispatch a hook event through the guard roster.
- `main() -> int` — CLI entry point for forge-hook-dispatch.

## `forge.hook_registry`

> _Read the canonical hook wiring every harness converter generates from._

- `class HookEntry` — One guard script to run, as a harness-neutral name plus timeout.
- `class HookGroup` — Entries sharing one event and matcher.
- `class HookWiringError` — The canonical wiring is missing, unparseable, or malformed.
- `_entry(raw: object, where: str) -> HookEntry` _(internal)_ — Build one :class:`HookEntry` from a parsed table.
- `read_wiring() -> dict[str, tuple[HookGroup, ...]]` — Return the canonical wiring, keyed by harness-neutral event name.
- `_group(raw: object, event: str) -> HookGroup` _(internal)_ — Validate one declared group and return it.
- `_resolved_agent(stem: str | None, event: str) -> str | None` _(internal)_ — Resolve a group's canonical agent stem to its generated name.
- `rendered_hooks(command_for: Callable[[str], str]) -> dict[str, list[dict[str, object]]]` — Render the wiring into the event/matcher/command shape harnesses use.
- `script_names() -> frozenset[str]` — Return every script the canonical wiring references.
- `required_scripts(source: Path, wired: frozenset[str]) -> frozenset[str]` — Return every script needed for the wired ones to run.
- `_vibe_extra_script_names() -> frozenset[str]` _(internal)_ — Return the script names the Vibe-only hook extras run.
- `validate_shipped_scripts(source: Path | None = None, *, include_vibe_extras: bool = True) -> frozenset[str]` — Return the full guard script set, failing closed if any is missing.

## `forge.import_graph`

> _Shared AST import-graph primitives._

- `closest_known(target: str, modules: AbstractSet[str]) -> str | None` — Resolve an import *target* to the deepest known module that covers it.
- `transitive_closure(graph: dict[str, set[str]], start: set[str]) -> set[str]` — Return the transitive import closure of *start* (inclusive).
- `ancestor_edges(modules: AbstractSet[str]) -> dict[str, set[str]]` — Map each known module to its known ancestor packages.
- `_rel_to_dotted(rel: Path) -> str | None` _(internal)_ — Convert a root-relative ``.py`` path to a dotted module name.
- `resolve_module_name(path: Path, package_roots: list[Path]) -> str | None` — Translate a ``.py`` path to a dotted module name.
- `resolve_package_module_name(path: Path, repo_root: Path) -> str | None` — Name a source file by its real import root, derived from package layout.
- `_is_type_checking_test(test: ast.expr) -> bool` _(internal)_ — Return whether an ``if`` test is the ``TYPE_CHECKING`` guard.
- `extract_import_targets(tree: ast.Module, current_module: str, *, include_type_checking: bool = False) -> set[str]` — Return the set of fully-qualified import-candidate targets.

## `forge.install_bootstrap`

> _install-forge-bootstrap — one-shot consumer onboarding._

- `class Step` — One bootstrap step.
- `_gate_skip_in_ci(_root: Path) -> str | None` _(internal)_ — Skip a step when running non-interactively per FOUNDATION §15.
- `_gate_labels(_root: Path) -> str | None` _(internal)_ — Skip ``install-forge-labels`` when ``gh`` or the GitHub remote is missing.
- `_gate_c4(root: Path) -> str | None` _(internal)_ — Skip ``forge-gen-c4`` when no C4 model is configured.
- `_gate_vibe(root: Path) -> str | None` _(internal)_ — Skip Vibe installation unless opted in via ``[tool.forge.vibe]``.
- `_run_step(step: Step, *, check_mode: bool, root: Path) -> int` _(internal)_ — Execute one bootstrap step. Return its exit code.
- `_resolve_steps(skip: Iterable[str]) -> list[Step]` _(internal)_ — Return the ordered step list with *skip* entries removed.
- `main() -> int` — Run every install / generator step in order. Return non-zero on failure.
- `run_in_process() -> int` — Re-enter :func:`main` with a clean one-element ``sys.argv``.

## `forge.install_claude`

> _install-forge-claude — generate forge's Claude Code integration in-repo._

- `hook_command(script: str) -> str` — Return the settings command string that runs *script*.
- `is_forge_group(group: object, scripts: frozenset[str]) -> bool` — Report whether a settings hook group is one forge owns.
- `forge_hook_groups() -> dict[str, list[dict[str, object]]]` — Build forge's hook registrations in Claude settings shape.
- `_drop_plugin_era_keys(settings: dict[str, object]) -> None` _(internal)_ — Remove settings that named forge's retired Claude Code plugin.
- `merge_settings(existing: dict[str, object], groups: dict[str, list[dict[str, object]]], scripts: frozenset[str]) -> dict[str, object]` — Return *existing* settings with forge's hook groups refreshed.
- `_write_if_changed(path: Path, content: str) -> bool` _(internal)_ — Write *content* to *path* only when it differs.
- `shipped_agent_files() -> list[Path]` — Return the agent definition files forge publishes.
- `shipped_skill_files() -> list[Path]` — Return the skill definition files forge publishes.
- `_for_claude(text: str) -> str` _(internal)_ — Rewrite shipped content into this harness's agent namespace.
- `_publish_agents(repo_root: Path, *, check: bool) -> list[str]` _(internal)_ — Copy shipped agents into ``.claude/agents/``.
- `_publish_skills(repo_root: Path, *, check: bool) -> list[str]` _(internal)_ — Copy shipped skills into ``.claude/skills/``.
- `_publish_hooks(repo_root: Path, scripts: frozenset[str], *, check: bool) -> list[str]` _(internal)_ — Copy the guard scripts into ``.claude/hooks/``, executable.
- `_render_ignore(scripts: frozenset[str]) -> str` _(internal)_ — Build the ``.claude/.gitignore`` that lists what forge generates.
- `previously_generated(repo_root: Path) -> frozenset[str]` — Return every path the last run recorded as forge's own.
- `_prune_stale(repo_root: Path, scripts: frozenset[str], owned: frozenset[str], *, check: bool) -> list[str]` _(internal)_ — Remove published files forge no longer ships.
- `_read_settings(settings_path: Path) -> tuple[dict[str, object], str | None]` _(internal)_ — Parse the settings file, or say why it cannot be merged into.
- `_publish_text(repo_root: Path, path: Path, text: str, *, check: bool) -> list[str]` _(internal)_ — Write *text* to *path* when it differs; under *check*, only report.
- `install_claude(repo_root: Path, *, check: bool = False) -> tuple[list[str], str | None]` — Generate the Claude Code integration for *repo_root*.
- `main() -> int` — CLI entry point.

## `forge.install_claudemd`

> _install-forge-claude-md — sync the forge foundation into a consumer repo._

- `_build_foundation_file(*, foundation: str) -> str` _(internal)_ — Render the full ``FOUNDATION.md`` content including markers.
- `_has_managed_markers(text: str) -> bool` _(internal)_ — Return True if *text* contains a forge-managed START/END pair.
- `sync_foundation(foundation_path: Path, *, check_only: bool = False, force: bool = False) -> bool` — Write or update ``FOUNDATION.md`` with the shipped foundation text.
- `_forge_docs_readme_text() -> str` _(internal)_ — Render the ``forge-docs/README.md`` never-edit notice.
- `_forge_docs_is_self(repo_root: Path) -> bool` _(internal)_ — Return whether *repo_root*'s ``forge-docs/`` IS the shipped canonical set.
- `_forge_docs_is_unmanaged(repo_root: Path) -> bool` _(internal)_ — Return whether an existing ``forge-docs/`` is NOT forge-managed.
- `sync_forge_docs(repo_root: Path, *, check_only: bool = False, force: bool = False) -> bool` — Mirror the shipped ``forge-docs/`` reference set into the consumer repo.
- `foundation_matches_installed(foundation_path: Path) -> bool` — Return whether *foundation_path* reproduces the installed foundation.
- `_claudemd_has_include(text: str) -> bool` _(internal)_ — Return True if *text* has an ``@FOUNDATION.md`` include directive.
- `scaffold_claudemd(claudemd_path: Path) -> bool` — Write a minimal scaffold ``CLAUDE.md`` if the file does not exist.
- `scaffold_claude_settings(settings_path: Path) -> bool` — Write a minimal ``.claude/settings.json`` if the file does not exist.
- `ensure_claude_hooks_dir(hooks_dir: Path) -> bool` — Create ``.claude/hooks/`` with a README documenting the path convention.
- `_installed_forge_scripts_version() -> str | None` _(internal)_ — Return the installed ``forge-scripts`` distribution version.
- `_upstream_cache_path() -> Path` _(internal)_ — Return the upstream-version-check cache file path.
- `class ChannelTags` — Latest release tag on each of forge's two upstream branches.
- `_read_upstream_cache(cache_path: Path, ttl_hours: int) -> ChannelTags | None` _(internal)_ — Return the cached channel tags if the cache is still fresh.
- `_write_upstream_cache(cache_path: Path, tags: ChannelTags) -> None` _(internal)_ — Persist the channel-tag snapshot + check timestamp.
- `_fetch_upstream_channel_tags() -> ChannelTags` _(internal)_ — Query GitHub for the latest tag on each forge release channel.
- `_is_behind(installed: str | None, latest: str | None) -> bool` _(internal)_ — Return ``True`` when *installed* is strictly older than *latest*.
- `_render_channel_warning(*, installed: str, subject: str, tags: ChannelTags, upgrade_hint_main: str, upgrade_hint_dev: str) -> str | None` _(internal)_ — Build the channel-aware warning text, or ``None`` when not behind.
- `check_upstream(*, cache_ttl_hours: int = _UPSTREAM_CACHE_TTL_HOURS_DEFAULT, fetch: Callable[[], ChannelTags] = _fetch_upstream_channel_tags) -> None` — Warn (only) when the installed forge-scripts is behind either release channel.
- `warn_claudemd_missing_include(claudemd_path: Path) -> None` — Log a warning when ``CLAUDE.md`` lacks the ``@FOUNDATION.md`` include.
- `migrate_inline_block(claudemd_path: Path) -> bool` — Convert a v1.1.2-style inline-block ``CLAUDE.md`` to the split layout.
- `main() -> int` — CLI entry point.

## `forge.install_githooks`

> _install-forge-githooks — wire forge's git hooks into a repo._

- `_installed_forge_version() -> str` _(internal)_ — Return the installed ``forge-scripts`` version, or ``0.0.0`` if absent.
- `_compute_body_sha(body: str) -> str` _(internal)_ — Return a short hex SHA-256 digest of *body* for marker embedding.
- `managed_marker(body_sha: str | None = None) -> str` — Render the managed-hook marker line.
- `_parse_marker(content: str) -> dict[str, str] | None` _(internal)_ — Extract the managed marker's fields from full hook content.
- `class HookSpec` — A git hook the installer maintains.
- `_hook_content(spec: HookSpec) -> str` _(internal)_ — Render the full file content for *spec*.
- `_is_managed(hook: Path) -> bool` _(internal)_ — Return True if *hook* carries any forge-managed marker.
- `_hook_body_from_content(content: str) -> str` _(internal)_ — Return the body portion of a managed hook file's full content.
- `_wrapper_is_unmodified(hook: Path, spec: HookSpec) -> bool` _(internal)_ — Return True when *hook* still carries the body forge originally wrote.
- `_backup_hook(hook: Path, forge_version: str) -> Path` _(internal)_ — Save the current hook content to a versioned backup file.
- `_write_hook(hook: Path, spec: HookSpec, forge_version: str, *, force: bool, refresh: bool = False) -> bool` _(internal)_ — Write *spec* to *hook*, honoring the wrapper-pattern contract.
- `_set_hooks_path(repo: Path, *, force: bool) -> None` _(internal)_ — Set ``core.hooksPath`` to ``.githooks``.
- `_write_version_sidecar(githooks_dir: Path, forge_version: str) -> None` _(internal)_ — Record the installed forge version in the gitignored sidecar.
- `_ensure_sidecar_gitignored(root: Path) -> None` _(internal)_ — Ensure the version sidecar path is listed in the repo ``.gitignore``.
- `main() -> int` — CLI entry point.

## `forge.install_labels`

> _install-forge-labels — install the forge canonical label schema into a repository._

- `_existing_labels(repo: str | None) -> set[str]` _(internal)_ — Return set of existing label names in the repo.
- `_create_label(label: dict[str, str], repo: str | None) -> bool` _(internal)_ — Create one label. Returns True on success.
- `main() -> int` — Install canonical foundation labels in the current GitHub repo.

## `forge.install_readme_badges`

> _install-forge-readme-badges — write a status-badge block into the README._

- `_shields_static(label: str, message: str, color: str) -> str` _(internal)_ — Build a static shields.io badge image URL.
- `_md(alt: str, image: str, link: str | None = None) -> str` _(internal)_ — Render one markdown badge (optionally wrapped in a link).
- `_pick_ci_workflow(wf_dir: Path) -> str | None` _(internal)_ — Choose the workflow file the CI badge should point at.
- `_extract_ci_badge(readme: str) -> str | None` _(internal)_ — Return the CI badge currently inside the managed block, if any.
- `_ci_badge(root: Path, slug: str | None, workflow: str | None) -> str | None` _(internal)_ — Build the GitHub Actions CI badge for the chosen workflow, if any.
- `_python_badge(data: dict) -> str | None` _(internal)_ — Build the Python-version badge from ``requires-python``.
- `_license_badge(data: dict) -> str | None` _(internal)_ — Build the License badge from ``[project].license``.
- `_ruff_badge() -> str` _(internal)_ — Return the static Ruff endpoint badge.
- `_claude_code_badge() -> str` _(internal)_ — Return the static Claude Code badge.
- `_forge_badge(root: Path) -> str` _(internal)_ — Build a forge-channel badge from the ``forge-scripts`` pip pin.
- `_coverage_badge(root: Path) -> str | None` _(internal)_ — Reference the local docstring-coverage SVG when forge has generated it.
- `build_badges(root: Path) -> list[str]` — Assemble the ordered list of markdown badges for this repo.
- `render_block(badges: list[str]) -> str` — Wrap *badges* in the forge-managed marker block.
- `inject(readme: str, block: str) -> str` — Insert or replace the managed badge block in *readme* (drift-aware).
- `_get_readme_path(root: Path) -> tuple[Path | None, int]` _(internal)_ — Load and validate the README path from config.
- `main() -> int` — CLI entry point.

## `forge.install_vibe`

> _install-forge-vibe — install and configure Mistral Vibe integration._

- `_generate_roster_sidecar(repo_root: Path) -> tuple[dict, list[str]]` _(internal)_ — Generate the roster sidecar from forge's canonical hook wiring.
- `_write_roster_sidecar(roster: dict, repo_root: Path) -> tuple[Path, int]` _(internal)_ — Write the roster sidecar to .vibe/forge-roster.json.
- `_extract_frontmatter_field(content: str, field: str) -> str` _(internal)_ — Extract a field from YAML frontmatter in an agent markdown file.
- `_extract_frontmatter_list(content: str, field: str) -> list[str]` _(internal)_ — Extract a YAML list field from frontmatter in an agent markdown file.
- `_generate_subagent_toml(agent_file: Path) -> tuple[str, str]` _(internal)_ — Generate a Vibe subagent TOML file from an agent.md file.
- `_generate_prompt_file(agent_file: Path) -> str` _(internal)_ — Generate a prompt file from an agent.md file.
- `_publish_subagents(agents_dir: Path, repo_root: Path, *, check_mode: bool = False) -> tuple[int, list[str]]` _(internal)_ — Generate subagent TOML + prompt pairs from agents/*.md.
- `_write_if_changed(path: Path, content: str) -> bool` _(internal)_ — Write content to path only when it differs; return True when written.
- `_ensure_gitignored(repo_root: Path) -> list[str]` _(internal)_ — Ensure the generated Vibe artifacts are gitignored in this repo.
- `_warn(warnings: list[str]) -> None` _(internal)_ — Write each warning to stderr.
- `_install_agents_md(repo_root: Path) -> bool` _(internal)_ — Regenerate AGENTS.md from FOUNDATION.md + CLAUDE.md with includes resolved.
- `_print_trust_summary(*, restart_needed: bool) -> None` _(internal)_ — Print the trust requirement and unenforced protections to stderr.
- `_artifact_snapshot(repo_root: Path) -> dict[str, str]` _(internal)_ — Map every generated Vibe artifact path to its content hash.
- `_configured_aliases(text: str) -> set[str]` _(internal)_ — Collect the aliases of every model entry in a config.toml fragment.
- `_write_model_presets(repo_root: Path) -> bool` _(internal)_ — Write forge-owned [[models]] presets into .vibe/config.toml.
- `install_vibe(repo_root: Path | None = None, *, check_mode: bool = False, verify_mode: bool = False) -> int` — Install Vibe integration for forge.
- `_missing_artifact_issues(repo_root: Path) -> list[str]` _(internal)_ — Check the required Vibe artifact paths exist and are non-empty.
- `_verify_vibe_installation(repo_root: Path | None = None) -> int` _(internal)_ — Verify existing Vibe installation.
- `main() -> int` — CLI entry point for install-forge-vibe.

## `forge.instruction_files`

> _Instruction-document text: packaged foundation, ``@``-includes, AGENTS.md._

- `shipped_path(rel: str) -> Path` — Resolve a forge-shipped source path — always from the package.
- `foundation_text() -> str` — Return the bundled FOUNDATION.md text shipped with the pip package.
- `resolve_includes(text: str, base_dir: Path, *, _seen: frozenset[Path] = frozenset()) -> str` — Replace whole-line ``@path`` directives with the referenced file's content.
- `flatten_agents_md(repo_root: Path) -> str | None` — Compose the flattened AGENTS.md for a checkout.
- `generated_name(canonical: str) -> str` — Return the name forge publishes a shipped agent or skill under.
- `renamed_frontmatter(text: str, canonical: str) -> str` — Rewrite a definition's ``name:`` field to the published name.

## `forge.intake`

> _forge-intake — one committed file per sighting of a problem not yet filed._

- `class Entry` — One intake file.
  - `slug(self) -> str` — The file name without ``.md``.
  - `branch(self) -> str` — The branch the sighting was recorded on, ``unknown`` if unset.
  - `occurrences(self) -> int` — Sightings this file stands for: its migrated count, else one.
  - `work(self) -> str` — The piece of work this sighting belongs to, for counting.
- `_inside(root: Path, raw: str) -> Path | None` _(internal)_ — Return *raw* resolved under *root*, or ``None`` if it escapes.
- `configured_dir(root: Path) -> Path` — Return the intake directory: ``[tool.forge.intake].dir`` or the default.
- `intake_relative_dir(root: Path) -> str` — Return the configured intake directory as a repo-relative POSIX path.
- `configured_redact(root: Path) -> tuple[str, ...]` — Return ``[tool.forge.intake].redact``: tokens findings must not contain.
- `parse_entry(path: Path, kind: str, *, base_branch: str = DEFAULT_BASE_BRANCH) -> Entry` — Read one intake file.
- `discover(intake_dir: Path, *, base_branch: str = DEFAULT_BASE_BRANCH) -> list[Entry]` — Return every entry under *intake_dir*, lessons first, by name.
- `is_record_path(path: str, intake_dir: str = DEFAULT_DIR) -> bool` — Return whether repo-relative *path* is a record the intake writes.
- `_is_entry_name(path: Path) -> bool` _(internal)_ — Return whether *path* is named like an entry, not README or ``_``-file.
- `_stem(word: str) -> str` _(internal)_ — Return *word* without a plural ending, so "bullets" matches "bullet".
- `_words(entry: Entry) -> set[str]` _(internal)_ — Return the comparison words of *entry*'s slug and title.
- `_similar(a: Entry, b: Entry) -> bool` _(internal)_ — Return whether *a* and *b* look like one problem (word overlap).
- `_linked(a: Entry, b: Entry) -> bool` _(internal)_ — Return whether either entry names the other in a ``sibling`` field.
- `group_entries(entries: list[Entry]) -> list[list[Entry]]` — Cluster entries of one kind that look like the same problem.
- `occurrence_count(group: list[Entry]) -> int` — Return the sightings *group* stands for.
- `occurrence_header(group: list[Entry]) -> str` — Return the header a filed issue carries for *group*.
- `_scan(entry: Entry, redact: tuple[str, ...]) -> list[str]` _(internal)_ — Return redaction problems in *entry*, as ``<line>: <what>``.
- `_shape_problems(entry: Entry) -> list[str]` _(internal)_ — Return missing-field and missing-evidence problems in *entry*.
- `_has_evidence(entry: Entry) -> bool` _(internal)_ — Return whether *entry*'s ``## Evidence`` section cites a place in the code.
- `check(intake_dir: Path, redact: tuple[str, ...]) -> list[str]` — Validate every entry under *intake_dir*.
- `_taken(path: Path) -> bool` _(internal)_ — Return whether *path* names anything, a dangling symlink included.
- `_create(path: Path, text: str) -> None` _(internal)_ — Write *text* to a new file at *path*.
- `_kind_folder(intake_dir: Path, kind: str) -> Path` _(internal)_ — Return *kind*'s directory under *intake_dir*, created if missing.
- `_unique_path(folder: Path, slug: str) -> Path` _(internal)_ — Return ``<slug>.md`` in *folder*, suffixed ``-2``, ``-3`` … if taken.
- `new_entry(intake_dir: Path, kind: str, slug: str, title: str, surface: str) -> Path` — Write a new stamped entry and return its path.
- `_write_once(folder: Path, slug: str, text: str) -> None` _(internal)_ — Write *text* as ``<slug>.md`` unless an earlier run already did.
- `_slugify(title: str) -> str` _(internal)_ — Return a deterministic slug for a migrated lesson title.
- `_legacy_sections(text: str) -> tuple[list[tuple[str, list[str]]], list[int]]` _(internal)_ — Split a legacy lessons file into ``(title, body lines)`` per ``## ``.
- `_migrated_text(title: str, body: list[str]) -> str` _(internal)_ — Render one legacy lesson section as an intake entry.
- `_scale_occurrences(text: str, repeats: int) -> str` _(internal)_ — Return migrated *text* with its count multiplied by *repeats*.
- `migrate_legacy_lessons(root: Path, intake_dir: Path) -> str | None` — Move ``docs/lessons.md`` into one lesson file per entry.
- `init(root: Path, intake_dir: Path) -> list[str]` — Create the intake layout and migrate the legacy lessons file.
- `retire(intake_dir: Path, paths: list[Path], issue_url: str, *, base_branch: str = DEFAULT_BASE_BRANCH) -> str` — Delete filed entries and record them in ``_LEDGER.md``.
- `_cmd_list(intake_dir: Path) -> int` _(internal)_ — Print every entry.
- `_cmd_group(intake_dir: Path, minimum: int, base_branch: str) -> int` _(internal)_ — Print groups whose occurrence count reaches *minimum*.
- `_cmd_check(root: Path, intake_dir: Path) -> int` _(internal)_ — Print check problems; exit 1 when there are any.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the ``forge-intake`` argument parser.
- `_dispatch_write(args: argparse.Namespace, root: Path, intake_dir: Path) -> None` _(internal)_ — Run the subcommands that write files; may raise ``ValueError``.
- `main(argv: list[str] | None = None) -> int` — Run ``forge-intake``.

## `forge.ledger`

> _Append-only ``key=value`` ledgers under ``code_health/``._

- `append_ledger_line(path: Path, fields: Mapping[str, object], *, tail: tuple[str, str] | None = None) -> None` — Append one timestamped ``key=value`` line to *path*.
- `append_jsonl_record(path: Path, record: Mapping[str, object]) -> None` — Append *record* to *path* as one JSON line.
- `_plain(value: object) -> str` _(internal)_ — Render a field value as one whitespace-free token.
- `_one_line(value: str) -> str` _(internal)_ — Fold line breaks in a tail value so the record stays one line.
- `parse_ledger(text: str, *, tail_key: str | None = None) -> list[dict[str, str]]` — Parse ledger lines into field mappings, skipping damaged ones.

## `forge.memory_audit`

> _forge-memory-audit — count new agent memories since the last audit._

- `note_names(memory_dir: Path) -> set[str]` — Return the memory note filenames in *memory_dir*.
- `read_audit_stamp(memory_dir: Path) -> tuple[str, set[str]] | None` — Return the last audit's date and the note names it saw.
- `write_audit_stamp(memory_dir: Path) -> Path` — Rewrite the stamp with today's date and the current note names.
- `new_notes(memory_dir: Path) -> set[str]` — Return the notes the last audit did not see.
- `_repo_root() -> Path` _(internal)_ — Return the git toplevel of the cwd, or the cwd outside a repo.
- `configured_threshold(repo_root: Path) -> int` — Return ``[tool.forge.memory_audit].threshold``.
- `_check_dir(memory_dir: Path) -> bool` _(internal)_ — Return whether *memory_dir* exists, explaining on stderr if not.
- `promotion_candidates(repo_root: Path) -> list[str]` — Return the lessons that have come up often enough to promote.
- `status(memory_dir: Path, repo_root: Path) -> int` — Print the new-memory count and whether to offer the audit.
- `stamp(memory_dir: Path) -> int` — Record the current notes as audited.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the ``forge-memory-audit`` argument parser.
- `main(argv: list[str] | None = None) -> int` — Run ``forge-memory-audit``.

## `forge.next_prep`

> _forge-next-prep — prepare main for the next task (fetch, pull, prune)._

- `_fetch_origin(repo_root: Path) -> bool` _(internal)_ — Run the bounded ``git fetch --prune`` the sync starts with.
- `_gone_branches(repo_root: Path) -> list[str]` _(internal)_ — Return local branch names whose tracking remote is ``[origin/...: gone]``.
- `_prune_gone_branches(repo_root: Path) -> tuple[list[str], list[str]]` _(internal)_ — ``git branch -d`` every branch whose remote is gone.
- `_log_prune_result(repo_root: Path) -> None` _(internal)_ — Prune stale local branches and log the outcome.
- `class PrLookup` — What ``gh`` said about the PRs whose head is one branch.
- `_gh_prs_for_head(repo_root: Path, branch: str) -> PrLookup` _(internal)_ — Ask ``gh`` for every PR (any state) whose head branch is *branch*.
- `_gh_pr_list_failure(stderr: str) -> PrLookup` _(internal)_ — Classify a non-zero ``gh pr list`` exit.
- `_parse_pr_list(stdout: str) -> PrLookup` _(internal)_ — Parse the JSON array ``gh pr list`` printed on success.
- `_remote_heads(repo_root: Path) -> dict[str, str] | None` _(internal)_ — Return ``{branch: tip sha}`` for every branch on origin, read live.
- `_origin_head_branch(repo_root: Path) -> str | None` _(internal)_ — Return the branch ``origin/HEAD`` points at, or ``None`` if unknown.
- `class RemotePruneReport` — What ``--prune-remote`` did, per branch.
- `_pr_verdict(prs: list[dict[str, object]], branch: str, base: str) -> tuple[Literal['open', 'unmerged', 'merged'], frozenset[str]]` _(internal)_ — Judge *branch* from its PRs.
- `_prune_merged_remote_branches(repo_root: Path, base_branch: str, *, pr_lister: PrLister | None = None) -> RemotePruneReport` _(internal)_ — Delete origin branches whose same-repo PR merged and whose tip is unchanged.
- `_delete_one(repo_root: Path, branch: str, sha: str, base_branch: str, report: RemotePruneReport) -> None` _(internal)_ — Delete *branch* on origin lease-pinned to *sha*, recording the outcome.
- `_log_remote_prune_result(repo_root: Path, base_branch: str, *, pr_lister: PrLister | None = None) -> None` _(internal)_ — Prune merged remote branches and log the outcome.
- `main() -> int` — Refresh main, optionally tag the release, prune stale local branches.
- `_pull_ff_only(repo_root: Path, target_branch: str) -> bool` _(internal)_ — Fast-forward *target_branch* from origin, bounded and prompt-free.
- `_tag_and_report(repo_root: Path, args: argparse.Namespace) -> int` _(internal)_ — Run the post-sync tail: optional prunes, advisory.

## `forge.pip_audit_json`

> _pip_audit_json — one shared pip-audit JSON invocation for both CVE steps._

- `class AuditRun` — One completed pip-audit invocation.
- `run_json(root: Path) -> AuditRun | None` — Run pip-audit once in JSON mode against *root*'s environment.
- `_dict_list(obj: dict, key: str) -> list[dict]` _(internal)_ — Return ``obj[key]`` filtered to ``dict`` entries, or ``[]``.
- `class Advisory` — One vulnerability pip-audit reported against one dependency.
  - `ids(self) -> frozenset[str]` — Return every ID this advisory answers to — the primary plus aliases.
- `advisories(data: dict) -> list[Advisory]` — Return one :class:`Advisory` per reported vulnerability, in report order.
- `ids_from_data(data: dict) -> set[str]` — Collect the advisory / CVE IDs from parsed pip-audit JSON.
- `has_vulns(data: dict) -> bool` — Report whether any scanned dependency carries a vulnerability.
- `render_report(data: dict) -> str` — Render parsed pip-audit JSON as the human-readable step-log body.
- `read_sidecar(repo_root: Path) -> dict | None` — Return the sidecar's parsed scan, or ``None`` when it cannot be trusted.
- `_scan_time_value(value: object) -> float | None` _(internal)_ — Return *value* as epoch seconds, or ``None`` when it is not a usable time.
- `sidecar_scanned_at(repo_root: Path) -> float | None` — Return when the last CVE scan ran, the one reader every age check uses.
- `scan_postdates_fork(scanned_at: float | None, forked_at: int | None) -> bool` — Whether a scan ran after the branch left its base.

## `forge.plan_check_cli`

> _forge-plan-check — the command line over the plan checks._

- `_classifier(root: Path) -> Callable[[str], PathClass]` _(internal)_ — Return the path classifier: built-in hub globs plus configured ones.
- `_overlap_classifier() -> Callable[[str], PathClass]` _(internal)_ — Return the classifier for ``overlap``, which needs no checkout.
- `_since_arg(value: str) -> datetime` _(internal)_ — Argparse type for ``--since``: an ISO-8601 timestamp.
- `_add_base(parser: argparse.ArgumentParser) -> None` _(internal)_ — Add the shared ``--base`` option to *parser*.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Return the ``forge-plan-check`` argument parser.
- `_base_ref(base: str | None, root: Path) -> tuple[str, str] | Report` _(internal)_ — Resolve and refresh the base ref, or return the refusal.
- `_local_note(report: Report, base_ref: str) -> Report` _(internal)_ — Open *report* with a note when history came from an unfetched local ref.
- `_track_order_cfg(root: Path) -> TrackOrderCfg` _(internal)_ — Return the track-order weights: shipped default plus configured overrides.
- `_run_drift(args: argparse.Namespace, source: GitHubSource) -> Report` _(internal)_ — Resolve and refresh the base ref, then run the drift check.
- `_run_current(args: argparse.Namespace, source: GitHubSource) -> Report` _(internal)_ — Resolve and refresh the base ref, then run the set currency check.
- `_run_merge_order(args: argparse.Namespace, source: GitHubSource) -> Report` _(internal)_ — List open PRs on the base, fetch their heads, then probe and order them.
- `_claim_body(branch: str) -> str` _(internal)_ — Return the frozen claim marker body for *branch*.
- `_claim_post_refusal(args: argparse.Namespace, source: GitHubSource) -> str | None` _(internal)_ — Return the refusal reason for a claim post, or None when it may proceed.
- `_run_claim(args: argparse.Namespace, source: GitHubSource) -> Report` _(internal)_ — Run the claim check, posting the frozen marker when ``--post`` is given.
- `_run_claimed(args: argparse.Namespace, source: GitHubSource) -> Report` _(internal)_ — List the in-execution claims as bare IDs, or as JSON with ``--json``.
- `main(argv: list[str] | None = None, source: GitHubSource | None = None) -> int` — Run one ``forge-plan-check`` subcommand and print its report.

## `forge.plan_staleness`

> _forge-plan-check — mechanical premise and prerequisite checks for validated plans._

- `class Merge` — One first-parent commit on the base branch touching named paths.
- `class Requires` — The ``Requires:`` entries parsed out of one or more texts.
- `class PlanLookup` — The outcome of looking for an issue's authenticated plan.
- `class PermissionSource` — The one read :class:`WriterCheck` needs.
  - `permission(self, login: str) -> str | None` — Return *login*'s permission on the repo (``admin``, ``write``, ...).
- `class GitHubSource` — The GitHub reads the checks perform; every method returns None on failure.
  - `issue(self, number: int) -> Issue | None` — Return issue *number* (body, labels, creation time).
  - `comments(self, number: int) -> list[Comment] | None` — Return every comment on issue *number*, an empty list when none.
  - `permission(self, login: str) -> str | None` — Return *login*'s permission on the repo (``admin``, ``write``, ...).
  - `ref_status(self, number: int) -> RefStatus | None` — Return the landing status of issue-or-PR *number*.
  - `pull_request(self, number: int) -> MergedPR | None` — Return PR *number*'s merge state, changed files and closed issues.
  - `open_issues(self) -> list[Issue] | None` — Return every open issue, comments included.
  - `open_pull_requests(self) -> list[OpenPR] | None` — Return every open PR with its head, base, changed files and closed issues.
- `class Report` — Lines to emit plus the counts that decide the exit code.
  - `note(self, line: str) -> None` — Record an informational *line*.
  - `finding(self, line: str) -> None` — Record a finding *line*.
  - `unknown(self, line: str) -> None` — Record an unknown-or-refused *line*.
  - `absorb(self, other: Report) -> None` — Append *other*'s lines and add its counts to this report's.
  - `exit_code(self) -> int` — Return 2 on any unknown, else 1 on any finding, else 0.
  - `render(self) -> str` — Return the report lines followed by one verdict line.
- `_requires_rest(line: str) -> str | None` _(internal)_ — Return the text after a ``Requires:`` marker on *line*, or None.
- `_is_requires_continuation(line: str) -> bool` _(internal)_ — Return whether *line* continues a soft-wrapped ``Requires:`` line.
- `parse_requires(texts: Iterable[str]) -> Requires` — Parse every ``Requires:`` line in *texts*, soft-wraps included.
- `prerequisite_verdict(status: RefStatus) -> tuple[bool, str]` — Decide whether one prerequisite has landed.
- `delivering_prs(statuses: Mapping[int, RefStatus]) -> dict[int, int]` — Map each merged PR that delivered a prerequisite to that prerequisite.
- `capped_echo(text: str) -> str` — Return *text* fenced and capped at :data:`ECHO_CAP` characters.
- `is_safe_path(path: str) -> bool` — Return whether *path* may be handed to git as a repo-relative pathspec.
- `named_paths(text: str) -> list[str]` — Return the repo-relative file paths *text* names, outside code fences.
- `authenticated_comment(comments: Iterable[Comment], is_writer: Callable[[str], bool | None], marker: str | tuple[str, ...]) -> PlanLookup` — Find the newest comment opening with *marker* whose author has write access.
- `authenticated_plan(comments: Iterable[Comment], is_writer: Callable[[str], bool | None]) -> PlanLookup` — Find the newest plan comment whose author has write access.
- `plan_paths(plan: Comment | None, body: str) -> tuple[list[str], bool]` — Return the files the plan names, falling back to the issue body's.
- `parse_timestamp(value: str) -> datetime` — Parse an ISO-8601 timestamp, reading a naive one as UTC.
- `parse_merge_log(raw: str) -> list[Merge]` — Parse ``git log --name-only -z --format=%x1e%H%x1f%cI%x1f%s`` output.
- `class WriterCheck` — Tri-state write-access predicate over a :class:`PermissionSource`, cached.
- `record_lookup(lookup: PlanLookup, number: int, report: Report, *, kind: str = 'plan') -> bool` — Write a comment lookup's notes into *report*; ``False`` when it is unknown.
- `issue_and_plan(source: GitHubSource, number: int, report: Report) -> tuple[Issue, Comment | None] | None` — Fetch issue *number* and its authenticated plan, recording failures.
- `_requires_texts(issue: Issue, plan: Comment | None) -> list[str]` _(internal)_ — Return the texts whose ``Requires:`` lines count: body, then plan.
- `_statuses(source: GitHubSource, refs: Iterable[int], report: Report) -> dict[int, RefStatus]` _(internal)_ — Look up each prerequisite, recording an unknown line per failure.
- `check_prerequisites(source: GitHubSource, number: int) -> Report` — Check that every prerequisite of issue *number* has landed.
- `class ClaimScan` — The sentinel-marker scan of one issue's comments, trust rule applied.
  - `active_ids(self) -> frozenset[int]` — Return the ids of claims no later PR-opened marker retires.
- `scan_claims(comments: Sequence[Comment], is_writer: Callable[[str], bool | None]) -> ClaimScan` — Split *comments*' sentinel markers into trusted buckets.
- `claim_detail(comment: Comment) -> tuple[str, str]` — Return the ``(branch, date)`` parsed out of a taken-up marker's body.
- `check_claim(source: GitHubSource, number: int) -> Report` — Read issue *number*'s claim state: is it free for a session to take?
- `_recheck_start(issue: Issue, plan_time: datetime, is_writer: Callable[[str], bool | None], report: Report) -> datetime | None` _(internal)_ — Return the drift window's start: the plan, or a newer recheck clearance.
- `_drift_window(issue: Issue, plan: Comment | None, since: datetime | None, report: Report, is_writer: Callable[[str], bool | None]) -> tuple[list[str], datetime] | None` _(internal)_ — Return the paths and cut-off drift checks, or None after a refusal.
- `_report_classified(merge: Merge, head: str, classify: Callable[[str], PathClass], report: Report) -> None` _(internal)_ — Record one merge by the kind of files it changed.
- `_report_merges(merges: Iterable[Merge], since: datetime, delivered: Mapping[int, int], report: Report, classify: Callable[[str], PathClass]) -> None` _(internal)_ — Record each merge after *since*: a note when it delivers a prerequisite.
- `check_drift(source: GitHubSource, number: int, *, since: datetime | None, log_merges: Callable[[list[str]], list[Merge] | None], classify: Callable[[str], PathClass] | None = None) -> Report` — List base-branch merges that touched the plan's files since *since*.
- `drift_from(source: GitHubSource, fetched: tuple[Issue, Comment | None], *, since: datetime | None, log_merges: Callable[[list[str]], list[Merge] | None], classify: Callable[[str], PathClass] | None = None) -> Report` — Run the drift check on an already-fetched issue and plan.
- `_check_overlap_issue(issue: Issue, files: set[str], is_writer: WriterCheck, report: Report, classify: Callable[[str], PathClass]) -> bool` _(internal)_ — Record whether open *issue*'s planned files intersect *files*.
- `check_overlap(source: GitHubSource, pr_number: int, *, classify: Callable[[str], PathClass] | None = None) -> Report` — List open issues whose plan names a file merged PR *pr_number* changed.
- `git_merge_log(root: Path, base_ref: str) -> Callable[[list[str]], list[Merge] | None]` — Return a ``log_merges`` callable over *base_ref*'s first-parent history.

## `forge.plan_staleness_gh`

> _GitHub reads for ``forge-plan-check``: the records and the ``gh api`` adapter._

- `class Comment` — One issue comment as the checks need it.
- `class Issue` — One issue; comments, title and update time come only from the open listing.
- `class RefStatus` — What GitHub reports about one ``Requires:`` reference.
- `class MergedPR` — A PR's merge state, changed files and the issues it closes.
- `class OpenPR` — An open PR as the set checks need it: where it points and what it touches.
- `_loads(raw: str | None) -> dict[str, Any] | None` _(internal)_ — Decode one JSON object; ``None`` for a failed call, bad JSON or a non-object.
- `_pages(raw: str | None) -> list[Any] | None` _(internal)_ — Flatten paginated output, or ``None`` when the call or any page failed.
- `_comment(item: dict[str, Any]) -> Comment` _(internal)_ — Build a :class:`Comment` from a projected JSON mapping.
- `_issue_status(number: int, data: dict[str, Any]) -> RefStatus` _(internal)_ — Map an ``Issue`` GraphQL node to a :class:`RefStatus`.
- `class _IncompleteListingError` _(internal)_ — An open issue or PR could not be read completely; the listing is unknown.
- `class GhSource` — Production ``GitHubSource`` over ``gh api``; ``None`` on any failure.
  - `issue(self, number: int) -> Issue | None` — Return issue *number* (body, labels, creation time).
  - `comments(self, number: int) -> list[Comment] | None` — Return every comment on issue *number*, an empty list when none.
  - `permission(self, login: str) -> str | None` — Return *login*'s permission on the repo (``admin``, ``write``, ...).
  - `ref_status(self, number: int) -> RefStatus | None` — Return the landing status of issue-or-PR *number*.
  - `pull_request(self, number: int) -> MergedPR | None` — Return PR *number*'s merge state, changed files and closed issues.
  - `open_pull_requests(self) -> list[OpenPR] | None` — Return every open PR with its head, base, changed files and closed issues.
  - `open_issues(self) -> list[Issue] | None` — Return every open issue, comments included.
  - `open_issue_count(self) -> int | None` — Return how many issues GitHub counts as open.
  - `repo_slug(self) -> str | None` — Return the repository's ``owner/name``.

## `forge.plan_tracks`

> _plan_tracks — ``forge-plan-check``'s checks across a set of issues or PRs._

- `class IssueFiles` — One open issue reduced to what grouping needs.
- `_track_labels(issue: Issue, report: Report) -> tuple[str, ...]` _(internal)_ — Return *issue*'s well-formed ``track:`` labels, noting any malformed one.
- `_issue_files(issue: Issue, is_writer: WriterCheck, report: Report, *, quiet: bool = False) -> IssueFiles | None` _(internal)_ — Reduce *issue* to its files and track labels, recording notes.
- `_select(issues: Sequence[Issue], numbers: Sequence[int], report: Report) -> list[Issue]` _(internal)_ — Return the listed issues the caller named (all when none), refusing others.
- `_report_pairs(files: Sequence[IssueFiles], report: Report, focus: frozenset[int]) -> None` _(internal)_ — Record every pair of issues naming a common file.
- `_report_prs(files: Sequence[IssueFiles], prs: Sequence[OpenPR], report: Report, focus: frozenset[int]) -> None` _(internal)_ — Record every open PR changing a file an issue names.
- `_report_shared_files(files: Sequence[IssueFiles], report: Report, focus: frozenset[int]) -> None` _(internal)_ — Record each file more than one issue names, most-named first.
- `_open_focus(issues: Sequence[Issue], focus: Sequence[int], report: Report) -> list[int]` _(internal)_ — Return the focus issues still open, noting each one that is not.
- `_report_placement_none(files: Sequence[IssueFiles], report: Report, focus: frozenset[int]) -> None` _(internal)_ — Say ``placement: none`` when nothing places the focus issues.
- `check_tracks(source: GitHubSource, numbers: Sequence[int] = (), *, focus: Sequence[int] = (), skip_closed_focus: bool = False) -> Report` — Report which open issues share files with each other and with open PRs.
- `_follow_ups(text: str) -> list[int] | None` _(internal)_ — Return the issues the wrap-up's ``Follow-ups:`` line names.
- `wrapup_follow_ups(source: GitHubSource, pr_number: int, report: Report) -> list[int] | None` — Return the follow-ups PR *pr_number*'s newest trusted wrap-up names.
- `check_tracks_from_pr(source: GitHubSource, pr_number: int, numbers: Sequence[int] = ()) -> Report` — Run :func:`check_tracks` focused on the follow-ups PR *pr_number* names.
- `plan_track_names(plan_body: str) -> set[str]` — Return every name a plan's ``track: <name>`` lines give, outside fences.
- `_plan_reason(names: set[str], track: str) -> str | None` _(internal)_ — Return why a plan naming *names* does not place its issue in *track*.
- `_exclusions(issue: Issue, track: str, is_writer: WriterCheck, report: Report) -> list[str] | None` _(internal)_ — Return every reason *issue* is not a member of *track*.
- `_names_track_in_text(issue: Issue, track: str) -> bool` _(internal)_ — Return whether any plan-marker comment on *issue* has *track*'s line.
- `check_track_members(source: GitHubSource, track: str) -> Report` — Report which open issues belong to track *track*, and why others do not.
- `_restricted(merges: list[Merge] | None) -> Callable[[list[str]], list[Merge] | None]` _(internal)_ — Return a ``log_merges`` callable answering from one listing.
- `_verdict_line(number: int, part: Report) -> str` _(internal)_ — Return the one-line per-issue verdict of the ``current`` check.
- `_is_weak_line(line: str) -> bool` _(internal)_ — Return whether *line* records a merge of only generated or shared files.
- `check_current(source: GitHubSource, numbers: Sequence[int], *, log_merges: Callable[[list[str]], list[Merge] | None], classify: Callable[[str], PathClass] | None = None) -> Report` — Run the drift check of each issue since it was filed, listing history once.
- `class ClaimedIssue` — One open issue whose pickup claim is in execution.
- `_scan_issue_claims(number: int, comments: Sequence, is_writer: WriterCheck, report: Report) -> list[ClaimedIssue]` _(internal)_ — Scan one issue's comments for in-execution claims, noting the report.
- `collect_claims(source: GitHubSource, numbers: Sequence[int] | None = None) -> tuple[list[ClaimedIssue], Report]` — List the issues whose claim marker is in execution, under the trust rule.
- `check_claimed(source: GitHubSource, numbers: Sequence[int] | None = None) -> Report` — Which issues are currently picked up, as a set check over open issues.
- `class _Entanglement` _(internal)_ — What the probes found about one PR: partner PR number to the reason.
  - `weight(self) -> tuple[int, int, int]` — Order PRs entangled with nothing first and the most entangled last.
- `_probe_base(pr: OpenPR, base_ref: str, probe: Callable[[str, str], bool | None], report: Report) -> bool | None` _(internal)_ — Probe *pr* against the base, recording the outcome.
- `_probe_pairs(found: Sequence[_Entanglement], probe: Callable[[str, str], bool | None], report: Report) -> None` _(internal)_ — Probe every pair of PRs, recording each entanglement on both sides.
- `_report_order(found: Sequence[_Entanglement], report: Report) -> None` _(internal)_ — Record the suggested merge order with its refresh-after notes.
- `_usable(prs: Sequence[OpenPR], report: Report, *, cap: int) -> list[OpenPR]` _(internal)_ — Return the PRs to probe: well-formed heads, at most *cap* of them.
- `check_merge_order(prs: Sequence[OpenPR], base_ref: str, probe: Callable[[str, str], bool | None], *, cap: int = MERGE_ORDER_CAP) -> Report` — Probe *prs* against the base and each other, then suggest a merge order.
- `git_merge_probe(root: Path) -> Callable[[str, str], bool | None]` — Return a merge probe over *root*'s object store.
- `fetch_pr_heads(root: Path, prs: Sequence[OpenPR], report: Report) -> list[OpenPR]` — Fetch each PR's head commit so it can be probed; drop the failures.
- `class TrackOrderCfg` — Ordering weights for ``track-order``; fields mirror the config table.
  - `category_rank(self, category: str) -> int` — Return *category*'s position in the precedence, unlisted last.
- `_category_precedence(raw_value: object, fallback: tuple[str, ...], warn: Callable[[str], None]) -> tuple[str, ...]` _(internal)_ — Return the configured category precedence, falling back per problem.
- `_direction(raw_value: object, allowed: frozenset[str], fallback: str, name: str, warn: Callable[[str], None]) -> str` _(internal)_ — Return the configured direction *name*, or *fallback* with a warning.
- `track_order_cfg_from_table(raw: object, warn: Callable[[str], None]) -> TrackOrderCfg` — Build weights from a raw ``[tool.forge.plan_check].track_order`` value.
- `class TrackEntry` — One ranking subject reduced to what ordering needs.
- `_tier_rank(labels: tuple[str, ...]) -> int` _(internal)_ — Return the best tier rank among *labels*; untriaged sorts last.
- `_issue_category(labels: tuple[str, ...], cfg: TrackOrderCfg) -> str` _(internal)_ — Return the issue's category: its best classifying label, else housekeeping.
- `_track_entry(name: str, members: Sequence[Issue], cfg: TrackOrderCfg, *, tracked: bool = True) -> TrackEntry` _(internal)_ — Reduce one track's members to an orderable entry.
- `_rank_untracked(untracked: Sequence[Issue], prs: Sequence[OpenPR], cfg: TrackOrderCfg, report: Report) -> tuple[list[TrackEntry], list[tuple[TrackEntry, str]]]` _(internal)_ — Classify each untracked issue as rankable or in-flight.
- `sort_track_entries(entries: Sequence[TrackEntry], cfg: TrackOrderCfg) -> list[TrackEntry]` — Return *entries* in priority order: tier, category, count, newest, name.
- `_group_tracks(issues: Sequence[Issue], report: Report) -> tuple[dict[str, list[Issue]], list[Issue]]` _(internal)_ — Group open issues by well-formed ``track:`` label.
- `_in_flight_reason(members: Sequence[Issue], prs: Sequence[OpenPR], *, single: bool = False) -> str | None` _(internal)_ — Return why the subject is in-flight, or None when it is plannable.
- `_open_pr_reason(members: Sequence[Issue], prs: Sequence[OpenPR], *, single: bool) -> str | None` _(internal)_ — Return why an open PR makes the subject in-flight, or None.
- `_restrict_groups(groups: dict[str, list[Issue]], only: Sequence[str], report: Report) -> dict[str, list[Issue]]` _(internal)_ — Restrict *groups* to the *only* track names, refusing malformed ones.
- `_tier_name(tier_rank: int) -> str` _(internal)_ — Return the tier label for *tier_rank*, or ``untriaged`` past the end.
- `_subject(entry: TrackEntry) -> tuple[str, str]` _(internal)_ — Return how *entry* is named in a report line, and its extent.
- `_plan_ready_suffix(entry: TrackEntry) -> str` _(internal)_ — Return the ``plan-ready`` clause for *entry*, empty when none is.
- `_order_line(position: int, entry: TrackEntry) -> str` _(internal)_ — Return the ``order:`` report line for *entry* at *position*.
- `check_track_order(source: GitHubSource, cfg: TrackOrderCfg | None = None, only: Sequence[str] = (), *, with_untracked: bool = False) -> Report` — Rank open ``track:`` groups, and optionally lone issues, by priority keys.

## `forge.plugin_roster`

> _Names forge's plugin ships, read from the packaged roster._

- `roster_names(kind: str) -> frozenset[str]` — Names listed under one ``[kind]`` table of the packaged roster.
- `shipped_plugin_names() -> frozenset[str]` — Every name the plugin addresses under its own namespace.
- `shipped_agent_names() -> frozenset[str]` — Agent names forge's plugin ships, without the namespace prefix.

## `forge.post_checkout`

> _forge-post-checkout — runs forge's managed post-checkout git-hook logic._

- `main(argv: list[str] | None = None) -> int` — Run the forge-managed post-checkout actions. Return an exit code.

## `forge.post_merge`

> _forge-post-merge — runs forge's managed post-merge git-hook logic._

- `main(argv: list[str] | None = None) -> int` — Run the forge-managed post-merge actions. Return an exit code.

## `forge.pr_create`

> _forge-pr-create — publish a pull request from the branch being published._

- `_disallowed_passthrough(extra: list[str]) -> str | None` _(internal)_ — Return the first passthrough flag that is not on the allowlist.
- `_earn_escape(root: Path, base: str, declared: str) -> str | None` _(internal)_ — Re-run the classifier so a reporter-skipping wrap-up is earned, not asserted.
- `_claim_emergency(root: Path, branch: str) -> str | None` _(internal)_ — Claim the armed emergency bypass for this publish, or refuse.
- `_pr_number_from_url(stdout: str) -> int | None` _(internal)_ — Return the PR number from the URL ``gh pr create`` prints, if any.
- `_existing_pr(branch: str) -> list[int] | None` _(internal)_ — List open PRs whose head is *branch*.
- `_publish_emergency(root: Path, branch: str, cmd: list[str]) -> int` _(internal)_ — Run ``gh pr create`` under a claimed bypass, then commit or release it.
- `_read_verified_wrapup(root: Path, branch: str) -> tuple[str | None, str | None]` _(internal)_ — Read the wrap-up and confirm it verifies this checkout's HEAD.
- `_cve_scan_refusal(root: Path, base: str) -> str | None` _(internal)_ — Refuse a branch with no trustworthy CVE scan since it left *base*.
- `_base_sync_refusal(root: Path, base: str, *, emergency: bool) -> str | None` _(internal)_ — Refuse a branch that is behind or conflicting with ``origin/<base>``.
- `_gate(root: Path, branch: str, base: str) -> tuple[str | None, bool]` _(internal)_ — Return why publication is refused, and whether it is an emergency.
- `_is_stdin_body(body_file: str) -> bool` _(internal)_ — Return whether *body_file* is a stdin alias.
- `_read_body(body_file: str) -> str | None` _(internal)_ — Return the PR body's text, or ``None`` when it cannot be read here.
- `_body_length_refusal(body: str) -> str | None` _(internal)_ — Return the refusal for a description far past its ceiling, or ``None``.
- `_branch_issue_refs(root: Path, base: str, branch: str) -> set[int]` _(internal)_ — Return the issue numbers this branch itself names.
- `_unconnected_close_refusal(body: str, root: Path, base: str, branch: str) -> str | None` _(internal)_ — Refuse close keywords naming an issue the branch has no connection to.
- `_warn_unlisted_closes(body: str) -> None` _(internal)_ — Warn when the body would close an issue forge's summary does not list.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the argument parser.
- `main() -> int` — Entry point for ``forge-pr-create``.
- `_body_refusal(body_file: str, root: Path, branch: str, base: str) -> str | None` _(internal)_ — Return why the PR body is refused, warning about unlisted closes when it passes.
- `_publish(root: Path, branch: str, cmd: list[str], *, is_emergency: bool) -> int` _(internal)_ — Publish through the emergency path or the normal ``gh pr create`` path.
- `_run_create(cmd: list[str]) -> int` _(internal)_ — Run the ``gh pr create`` command and map its outcome to an exit code.

## `forge.pr_delta`

> _pr_delta — thresholds and helpers for forge-pr-manager finalization short-circuits._

- `path_classifier(extra_hub: Sequence[str] = ()) -> Callable[[str], PathClass]` — Return a classifier sorting a path into generated, hub or other.
- `extract_verified_shas(text: str) -> list[str]` — Return every ``verified-at:`` SHA referenced in *text*.
- `extract_verified_bases(text: str) -> list[str]` — Return every ``verified-base:`` branch name referenced in *text*.
- `fenced_line_indexes(lines: list[str]) -> set[int]` — Return the indexes of *lines* inside fenced code blocks, delimiters included.
- `strip_fences(lines: list[str]) -> list[str]` — Return *lines* without fenced code blocks (fence lines included).
- `find_closing_refs(text: str) -> list[int]` — Return the issue numbers a PR body or commit message would close.
- `find_loose_closing_refs(text: str) -> list[int]` — Return the closing-keyword ``#N`` references anywhere in *text*.
- `unlisted_closing_refs(body: str) -> list[int]` — Return closing-keyword refs in *body* that the strict counter omits.
- `touches_high_blast_radius(changed_paths: list[str]) -> list[str]` — Return the subset of *changed_paths* under :data:`HIGH_BLAST_RADIUS_PATHS`.
- `configured_docs_only_globs(repo_root: Path) -> tuple[str, ...]` — Return the consumer's extra docs-only globs from ``[tool.forge.pr]``.
- `docs_only_diff(changed_paths: list[str], extra_globs: tuple[str, ...] = ()) -> bool` — Return whether a diff qualifies for the docs-only light path.
- `regen_only_diff(changed_paths: list[str]) -> bool` — Return whether every changed path is a forge-managed regen artifact.
- `touches_source_paths(changed_paths: list[str]) -> list[str]` — Return the subset of *changed_paths* under :data:`SOURCE_PATHS`.
- `touches_rule_surface(changed_paths: list[str]) -> bool` — Return whether any of *changed_paths* is under :data:`RULE_SURFACE_PATHS`.
- `reviewable_adds(added_paths: list[str], *, intake_dir: str = INTAKE_DEFAULT_DIR) -> list[str]` — Return the subset of *added_paths* the prior-art gate must see.
- `_is_fragment_path(path: str) -> bool` _(internal)_ — Whether *path* is a changelog fragment by directory AND by name.
- `light_wrapup_decision(*, line_count: int, changed_paths: list[str], added_paths: list[str], intake_dir: str = INTAKE_DEFAULT_DIR) -> tuple[bool, str]` — Decide whether a diff qualifies for the light wrap-up path.
- `delta_decision(*, line_count: int, changed_paths: list[str]) -> tuple[bool, str]` — Decide whether a follow-up diff qualifies for delta-mode re-check.
- `regen_commands(repo_root: Path) -> dict[str, tuple[str, ...]]` — Return :data:`REGEN_COMMANDS` filtered to the artifacts this repo generates.

## `forge.pr_draft`

> _forge-pr-draft — return a ready PR to draft on rework._

- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the argument parser.
- `main() -> int` — Entry point for ``forge-pr-draft``.

## `forge.pr_evidence`

> _Review evidence pack for ``forge-pr-plan --evidence``._

- `class _UnavailableError` _(internal)_ — An item that ran but produced no usable result.
- `_run_tool(argv: Sequence[str], *, cwd: Path, timeout: float) -> subprocess.CompletedProcess[str]` _(internal)_ — Run one pack tool — the module's single subprocess seam.
- `_reason(exc: Exception) -> str` _(internal)_ — Describe in one line why an item is unavailable.
- `_data(text: str) -> list[str]` _(internal)_ — Fence untrusted *text* as data: capped, then sanitized line by line.
- `_section(title: str, build: Callable[[], list[str]]) -> list[str]` _(internal)_ — Render one pack section, or its ``unavailable`` line when *build* fails.
- `_item(label: str, build: Callable[[], list[str]]) -> list[str]` _(internal)_ — Render one bullet item, isolating its failure from its siblings.
- `_pr_lines(root: Path, base: str, plan: Mapping[str, object], added: Sequence[str]) -> list[str]` _(internal)_ — Render the PR identity: head, base, mode, diff stat, added files.
- `_timing_snapshot(root: Path, log_name: str = 'precommit_timing') -> dict[str, str]` _(internal)_ — Return the step markers of a ``forge-precommit`` timing log.
- `_health_lines(root: Path) -> list[str]` _(internal)_ — Render each log's freshness beside the latest pre-commit step marker.
- `_audit_result(root: Path, name: str, current: str | None) -> list[str]` _(internal)_ — Run one audit at changed scope and read its findings back.
- `_reported_audit(root: Path, name: str, current: str | None) -> list[str]` _(internal)_ — Report an audit the pack does not run: its log's freshness and count.
- `_audit_lines(root: Path, base: str, current: str | None) -> list[str]` _(internal)_ — Run dup at changed scope; report every other audit log.
- `_gate_steps(root: Path) -> list[str]` _(internal)_ — Return the ``forge-precommit`` steps that check the generated artifacts.
- `_gate_lines(root: Path) -> tuple[list[str], bool]` _(internal)_ — Run the generated-artifact checks through ``forge-precommit --only``.
- `_design_lines(root: Path, base: str) -> list[str]` _(internal)_ — Run the design checks in the review-time context and render the result.
- `_design_summary(returncode: int, verdicts: Sequence[str]) -> str` _(internal)_ — Summarise a review-time design run in one line.
- `_design_section(root: Path, base: str) -> list[str]` _(internal)_ — Render the design-checks section where the repo enabled a design step.
- `_surface_lines(root: Path, base: str, *, digest_checked: bool) -> list[str]` _(internal)_ — Render the committed api-digest's changed lines over ``base...HEAD``.
- `_fragment_line(root: Path, base: str) -> str` _(internal)_ — Describe the branch's changelog fragments, naming the base compared with.
- `_wiring_lines(root: Path, base: str, pr_body: str | None, *, pr_named: bool) -> list[str]` _(internal)_ — Render closing keywords and changelog-fragment presence.
- `class PackInputs` — The PR-specific inputs an evidence pack is rendered from.
- `build_pack(root: Path, inputs: PackInputs) -> str` — Gather the evidence and render the pack.
- `write_pack(root: Path, inputs: PackInputs) -> Path` — Build the pack and write it to ``code_health/pr_evidence.log``.

## `forge.pr_metrics`

> _``forge-metrics``: what each merged PR cost, kept in a local database._

- `class PrFacts` — What GitHub says about one merged PR (held in memory, never stored).
- `class MetricsError` — The database or the roster is not in a state forge-metrics can use.
- `pr_key(secret: str, repo_id: str, number: int) -> str` — The stored key of PR *number*: stable, but no PR number in sight.
- `class RepoKeys` — What keys one repo's PRs: its id and the machine's secret.
  - `pr_key(self, number: int) -> str` — The stored key of this repo's PR *number*.
- `_rekey_plain(conn: sqlite3.Connection, secret: str) -> None` _(internal)_ — Turn plain ``sha256`` keys of a version-2 database into HMAC keys.
- `open_db(path: Path, secret: str) -> sqlite3.Connection` — Open the metrics database, creating file and schema on first use.
- `fold_agent_types(tokens: dict[str, TokenUsage]) -> dict[str, TokenUsage]` — Per-type usage, every type nobody public ships summed under ``other``.
- `safe_model(model: str | None) -> str | None` — *model* when it looks like a model id, ``other`` when not.
- `_ids_path() -> Path` _(internal)_ — The ``repo-ids.json`` file.
- `_read_repo_ids(path: Path) -> dict[str, str]` _(internal)_ — The ``repo-ids.json`` content; empty when absent or unreadable.
- `_write_repo_ids(path: Path, ids: dict[str, str]) -> None` _(internal)_ — Save *ids* atomically, readable by the owner only (it holds the secret).
- `machine_secret() -> str` — The machine's ``pr_key`` secret, minted (32 random bytes) on first use.
- `lookup_repo_id(slug: str) -> str | None` — The random id standing for repo *slug* in the database, if minted.
- `ensure_repo_id(slug: str) -> str` — The id of repo *slug*, minted (``uuid4``) and saved on first use.
- `pr_summary(tally: BranchUsageTally, facts: PrFacts) -> BranchSummary | None` — The PR's share of its head branch's transcript records.
- `review_rounds(summary: BranchSummary) -> int` — Review rounds on the PR, from reporter runs.
- `_write_pr(conn: sqlite3.Connection, key: str, repo_id: str, values: dict[str, Any], tokens: dict[str, TokenUsage]) -> None` _(internal)_ — Upsert one ``prs`` row and replace its ``pr_tokens`` rows.
- `record_pr(conn: sqlite3.Connection, repo: RepoKeys, facts: PrFacts, tally: BranchUsageTally, *, version: str | None) -> None` — Replace *facts*' PR row with what GitHub and the transcripts say now.
- `_unattributed_rows(repo_id: str, days: dict[tuple[str, str], TokenUsage]) -> list[tuple[Any, ...]]` _(internal)_ — Per-day base-branch usage as ``unattributed`` rows, agent types folded.
- `_keep_unattributed(conn: sqlite3.Connection, repo_id: str, days: dict[tuple[str, str], TokenUsage]) -> None` _(internal)_ — Upsert per-day base-branch usage, never shrinking, never adding.
- `record_unattributed(conn: sqlite3.Connection, repo_id: str, tally: BranchUsageTally, base_branch: str) -> None` — Keep base-branch usage per day and agent type.
- `record_bench_run(conn: sqlite3.Connection, outcome: BenchOutcome) -> None` — Store one benchmark run and its tokens per agent type.
- `_legacy_rows(old: sqlite3.Connection, repo: RepoKeys) -> list[tuple[str, dict[str, Any]]]` _(internal)_ — A per-repo database's PRs as ``(pr_key, values)``, names dropped.
- `_legacy_tokens(old: sqlite3.Connection, query: str) -> dict[Any, dict[str, TokenUsage]]` _(internal)_ — Usage per key (PR number or day) per agent type from a legacy table.
- `_import_legacy(conn: sqlite3.Connection, path: Path, repo: RepoKeys) -> int` _(internal)_ — Copy one per-repo database into *conn*, anonymised, in one transaction.
- `legacy_paths(data_dir: Path) -> list[Path]` — Per-repo databases of earlier versions still on disk.
- `migrate_legacy(conn: sqlite3.Connection, paths: list[Path], secret: str) -> int` — Import per-repo databases of earlier versions, then delete them.
- `_int(value: object) -> int` _(internal)_ — A JSON count as int, ``0`` for anything else.
- `facts_from_api(pull: dict[str, Any], wrapups: int, same_head_merges: Iterable[str] = ()) -> PrFacts | None` — Build :class:`PrFacts` from a ``GET /pulls/N`` response.
- `fetch_facts(number: int) -> PrFacts | None` — Read PR *number* and count its wrap-ups through ``gh api``.
- `class MergedPr` — One merged PR from GitHub's closed-PR list.
- `merged_prs() -> list[MergedPr]` — The newest merged PRs.
- `_is_sha(value: object) -> bool` _(internal)_ — Whether *value* is a full hex commit id (safe to hand to git).
- `_git(root: Path, *args: str, timeout: float = _GIT_TIMEOUT_S) -> str | None` _(internal)_ — Run a read-only git command in *root*; ``None`` when it fails.
- `version_at_merge(root: Path, merge_sha: str | None) -> str | None` — The forge release a PR was built with, read from its merge commit.
- `pending_prs(conn: sqlite3.Connection, repo: RepoKeys, merged: Iterable[MergedPr], tally: BranchUsageTally, *, limit: int) -> list[int]` — The merged PRs backfill would record: not yet in the database, with usage.
- `backfill(conn: sqlite3.Connection, root: Path, repo: RepoKeys, tally: BranchUsageTally, numbers: Iterable[int]) -> list[int]` — Record the given merged PRs, skipping any that cannot be read.
- `refresh_versions(conn: sqlite3.Connection, root: Path, repo: RepoKeys, merged: Iterable[MergedPr]) -> int` — Rewrite the forge version of PRs already recorded, nothing else.
- `default_db_path() -> Path` — Where the machine's metrics database lives.
- `_scan(root: Path, explicit: list[Path] | None, keep: TranscriptFilter | None = None) -> BranchUsageTally` _(internal)_ — Read the transcripts of every checkout of the repo (or *explicit*).
- `pr_filter(facts: PrFacts, base_branch: str) -> TranscriptFilter` — The transcript files one PR's record needs.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — The ``forge-metrics`` argument parser.
- `_add_bench_commands(bench: argparse.ArgumentParser) -> None` _(internal)_ — Add ``bench``'s subcommands.
- `_record(conn: sqlite3.Connection, root: Path, repo: RepoKeys, args: argparse.Namespace) -> int` _(internal)_ — Run ``record`` or ``backfill``.
- `_repo_prefix(root: Path, wanted: str | None) -> str | None` _(internal)_ — The repo id prefix ``report --repo`` selects.
- `_read(conn: sqlite3.Connection, root: Path, args: argparse.Namespace) -> int` _(internal)_ — Run ``report`` or ``export``.
- `_next_run_n(conn: sqlite3.Connection, task_id: str) -> int` _(internal)_ — One past the highest recorded run number of *task_id*.
- `_bench_start(conn: sqlite3.Connection, data: Path, args: argparse.Namespace) -> int` _(internal)_ — Run ``bench start``: prepare the clone, print the prompt and the command.
- `_share(conn: sqlite3.Connection, clone: Path) -> None` _(internal)_ — Share every local benchmark run to the sandbox's results files.
- `_bench_status(conn: sqlite3.Connection) -> int` _(internal)_ — Print the run in progress (if any) and one line per recorded run.
- `_bench(conn: sqlite3.Connection, args: argparse.Namespace) -> int` _(internal)_ — Run ``bench init``, ``start``, ``finish``, ``report`` or ``status``.
- `_publish(conn: sqlite3.Connection, args: argparse.Namespace) -> int` _(internal)_ — Run ``publish``: write the public files locally, or push them.
- `_refuse(exc: MetricsError | BenchError | PublishError) -> int` _(internal)_ — Report a refusal the user can act on, without a traceback.
- `_run_subcommand(conn: sqlite3.Connection, root: Path, secret: str, args: argparse.Namespace) -> int` _(internal)_ — Run the subcommand *args* names against the open database.
- `main(argv: list[str] | None = None) -> int` — Entry point for ``forge-metrics``.

## `forge.pr_metrics_bench`

> _``forge-metrics bench``: fixed tasks, run by hand, to compare forge versions._

- `class BenchError` — The sandbox, the clone or the run marker is not usable; the user can act.
- `class Completed` — What one external command did.
  - `ok(self) -> bool` — Whether it exited 0.
- `class Runner` — Runs one external command; the seam tests replace.
- `run_command(argv: Sequence[str], *, cwd: Path, timeout: float | None = None) -> Completed` — Run *argv* without a terminal, bounded by *timeout*.
- `_tail(result: Completed) -> str` _(internal)_ — The end of a failed command's output, for a message.
- `class Check` — One outcome check of a task, run in the clone at ``finish``.
- `class Task` — One benchmark task.
  - `data_files(self) -> list[str]` — Every ``files/`` data path the task names.
- `bench_data() -> contextlib.AbstractContextManager[Path]` — The bench package data as a directory on disk.
- `load_tasks(data: Path) -> dict[str, Task]` — The shipped tasks, by id.
- `task_prompt(task: Task, data: Path, branch: str) -> str` — The full prompt of *task*: its request, then the shared workflow rules.
- `_target_name(name: str) -> str` _(internal)_ — The name a shipped data file takes in a checkout.
- `install_file(src: Path, dest: Path) -> None` — Copy one data file into a checkout, creating its directory.
- `materialise_sample(sample: Path, dest: Path) -> list[Path]` — Copy the sample project into *dest*, data names turned into real ones.
- `class Sandbox` — The private repo benchmark runs use, and the tag they start from.
- `_write_private(path: Path, payload: Mapping[str, object]) -> None` _(internal)_ — Write *payload* as JSON, readable by the owner only.
- `_read_json(path: Path) -> dict[str, object] | None` _(internal)_ — A JSON object file, ``None`` when absent or unreadable.
- `valid_slug(slug: str) -> bool` — Whether *slug* is a plain ``owner/name``.
- `read_sandbox() -> Sandbox | None` — The sandbox ``init`` recorded, if any.
- `write_sandbox(sandbox: Sandbox) -> None` — Save *sandbox* to ``bench.json``.
- `class Marker` — The run between ``start`` and ``finish`` (local only).
- `class RunRequest` — What the user asked ``start`` for, beside the task.
- `marker_path() -> Path` — The local ``bench-run.json``.
- `read_marker() -> Marker | None` — The run in progress, if any.
- `default_clone_dir() -> Path` — Where ``start`` keeps the sandbox clone unless told otherwise.
- `check_access(slug: str, runner: Runner, cwd: Path) -> None` — Refuse a sandbox that is not private or that the user does not own.
- `check_empty(slug: str, runner: Runner, cwd: Path) -> None` — Refuse a repo with any branch.
- `_seed(clone: Path, data: Path, runner: Runner) -> None` _(internal)_ — Fill *clone* with the sample project set up by the running forge, commit.
- `init_sandbox(slug: str, *, data: Path, runner: Runner = run_command, workdir: Path | None = None) -> Sandbox` — Fill the empty private repo *slug* and tag its starting point.
- `_now() -> str` _(internal)_ — The current UTC time, to the second.
- `_require_sandbox() -> Sandbox` _(internal)_ — The recorded sandbox.
- `sync_clone(sandbox: Sandbox, clone: Path, seams: Seams) -> None` — Make sure *clone* is a fetched clone of the sandbox, cloning on first use.
- `_ready_clone(sandbox: Sandbox, clone: Path, seams: Seams) -> None` _(internal)_ — Make sure *clone* is a clean, fetched clone of the sandbox.
- `_free_branch(clone: Path, task_id: str, first_n: int) -> tuple[str, int]` _(internal)_ — The first ``bench/<task>-<n>`` branch name not taken locally or on origin.
- `class Seams` — The external-command seams a run uses; tests replace them.
- `require_release(value: str, tag_lookup: Callable[[str], TagLookup]) -> str` — The forge release *value* names, checked to be tagged upstream.
- `_pin_forge(clone: Path, version: str) -> str` _(internal)_ — Pin forge ``v<version>`` in the clone's dev extra and commit it.
- `_ensure_env(clone: Path, version: str, runner: Runner) -> bool` _(internal)_ — Give the clone a ``.venv`` running forge *version*, reusing a matching one.
- `integration_command(clone: str | Path) -> str` — The command that generates the clone's Claude Code integration.
- `_install_integration(clone: Path, runner: Runner) -> bool` _(internal)_ — Generate the pinned release's Claude Code integration in the clone.
- `_install_forge(clone: Path, branch: str, version: str, runner: Runner) -> tuple[str, bool]` _(internal)_ — Pin, install and sync forge *version* in the clone on *branch*.
- `start_run(task: Task, request: RunRequest, *, data: Path, seams: Seams = DEFAULT_SEAMS) -> tuple[Marker, str]` — Put the sandbox clone on a fresh branch for *task* and record the marker.
- `session_line(marker: Marker) -> str` — The command to paste to start the session.
- `class BenchOutcome` — What one run measured, as the database writer stores it.
- `_venv_forge_version(clone: Path) -> str | None` _(internal)_ — The forge release installed in the clone's ``.venv``.
- `_clone_tool(clone: Path, name: str) -> list[str]` _(internal)_ — Argv running *name* from the clone's ``.venv``, else the running forge.
- `_pytest(clone: Path) -> list[str]` _(internal)_ — Argv running the clone's tests quietly, writing no cache into it.
- `_numstat(clone: Path, base: str) -> tuple[int, int, int]` _(internal)_ — Files, lines added and removed since *base*, uncommitted work included.
- `run_check(check: Check, index: int, clone: Path, data: Path, runner: Runner) -> bool` — Run one outcome check in the clone; a hidden test file is removed after.
- `_find_pr(slug: str, branch: str, runner: Runner, cwd: Path) -> int | None` _(internal)_ — The PR opened from *branch* in the sandbox, if any.
- `_wrapups(slug: str, number: int, runner: Runner, cwd: Path) -> int` _(internal)_ — Wrap-ups posted on the PR: comments opening with ``verified-at:``.
- `collect(outcome: BenchOutcome, marker: Marker, task: Task, data: Path, runner: Runner) -> None` — Fill *outcome* with what the clone and its transcripts show.
- `close_out(outcome: BenchOutcome, marker: Marker, slug: str, runner: Runner) -> None` — Record the PR facts, close the PR unmerged and delete the run's branch.
- `finish_run(*, data: Path, record: Callable[[BenchOutcome], None], clone: Path | None = None, seams: Seams = DEFAULT_SEAMS, share: Callable[[Path], None] | None = None) -> BenchOutcome` — Record the started run, close its PR, delete its branch, clear the marker.

## `forge.pr_metrics_bench_results`

> _Benchmark results kept in the sandbox repo, so any machine can run the bench._

- `parse_results(text: str | None) -> dict[str, dict[str, Any]]` — The run entries of a ``benchmarks.json`` text, by run id.
- `merge_results(existing: dict[str, dict[str, Any]], rows: list[BenchRow]) -> dict[str, dict[str, Any]]` — *existing* entries with *rows* added; a run already there is replaced.
- `results_rows(entries: dict[str, dict[str, Any]]) -> list[BenchRow]` — Entries as report rows, oldest recorded first.
- `results_files(entries: dict[str, dict[str, Any]]) -> dict[str, str]` — The two results files for *entries*, in a stable form.
- `read_remote_results(clone: Path) -> dict[str, dict[str, Any]]` — The entries on the sandbox's ``main`` as last fetched into *clone*.
- `_fetch(repo: Path) -> None` _(internal)_ — Fetch the sandbox's ``main``.
- `_merge_main(tree: Path) -> bool` _(internal)_ — Bring ``origin/main`` into the clone's ``main``, results conflicts allowed.
- `_write_and_commit(tree: Path, rows: list[BenchRow]) -> None` _(internal)_ — Write the merged results into the clone and commit them.
- `_check_origin(tree: Path, slug: str, seams: Seams) -> None` _(internal)_ — Refuse to push unless the clone's ``origin`` is still the sandbox.
- `_push_results(tree: Path, rows: list[BenchRow], slug: str, seams: Seams) -> bool` _(internal)_ — Merge, write, commit and push, retrying after a rejected push.
- `_onto_main(clone: Path) -> None` _(internal)_ — Switch the clean clone to ``main``, fast-forwarded to the sandbox's.
- `share_results(clone: Path, rows: list[BenchRow], *, slug: str, seams: Seams = DEFAULT_SEAMS) -> bool` — Put *rows* into the sandbox's results files, committed on ``main``.
- `sandbox_rows(clone: Path | None = None, *, task: str | None = None, seams: Seams = DEFAULT_SEAMS) -> list[BenchRow]` — Every run in the sandbox's results file, from any machine.

## `forge.pr_metrics_charts`

> _Inline SVG charts for the ``forge-metrics`` HTML page._

- `class Series` — One named line: a value per chart column, ``None`` for a gap.
- `class Dot` — One point of a time chart.
- `class Change` — A series moving from one version to the next on *day*.
- `class Scale` — A y scale over ``lo``..``hi``, linear or log10.
  - `y(self, value: float) -> float` — Chart y of *value*.
  - `ticks(self) -> list[float]` — Tick values: powers of ten when log, else evenly spaced.
- `fit_scale(values: list[float], *, allow_log: bool = False) -> Scale` — A scale fitted to the data's actual range.
- `_nice_step(span: float) -> float` _(internal)_ — A 1, 2 or 5 times 10^k tick step giving about four ticks over *span*.
- `fmt_number(value: float) -> str` — An axis, tooltip or table number: compact from 1000, else short decimal.
- `series_class(index: int) -> str` — CSS class of the *index*-th series: a fixed slot, never cycled.
- `_svg(label: str, y_title: str, body: str) -> str` _(internal)_ — Wrap chart *body* in an ``<svg>`` with plot frame and y-axis title.
- `_y_axis(scale: Scale) -> str` _(internal)_ — Grid lines and tick labels for *scale*, noting a log scale.
- `_plot(label: str, y_title: str, values: list[float], layers: Callable[[Scale], list[str]], *, allow_log: bool = False) -> str` _(internal)_ — One chart: fit its single scale, draw the axis, then *layers*.
- `_x_label(x: float, text: str) -> str` _(internal)_ — One slanted x-axis label under the plot.
- `_series(index: int, name: str, points: list[tuple[float, float | None, str]], scale: Scale, *, joined: bool) -> str` _(internal)_ — One series' marks; ``None`` values break the line (a gap, never zero).
- `category_chart(columns: list[str], series: list[Series], *, label: str, y_title: str) -> str` — A line chart over named columns, one line per series.
- `_change_marks(changes: list[Change], x_of: Callable[[str], float]) -> str` _(internal)_ — Dashed lines on days a series moved version; tooltips list each move.
- `time_chart(dots: list[Dot], changes: list[Change], *, label: str, y_title: str) -> str` — Dots by day, version changes marked; log scale past a 100x range.
- `_iso(ordinal: int) -> str` _(internal)_ — An ordinal day as ISO text.

## `forge.pr_metrics_publish`

> _``forge-metrics publish``: the public metrics page, pushed to a page repo._

- `class PublishError` — The target repo is refused, or cloning or pushing failed.
- `class Published` — What a publish did.
- `_scatter_key(row: PrRow) -> str` _(internal)_ — A stable, merge-order-free sort key: a hash of the row's own PR key.
- `public_order(rows: list[PrRow]) -> list[PrRow]` — *rows* grouped by forge version (release order), scattered in each group.
- `public_rows(rows: list[PrRow], forge_repo_id: str | None) -> list[PrRow]` — *rows* relabelled ``forge`` / ``external`` and in :func:`public_order`.
- `_nav(active: str) -> str` _(internal)_ — The shared top navigation across the public pages.
- `_public_page(title: str, intro: str, body: str, active: str) -> str` _(internal)_ — A public page with the shared site nav above the intro.
- `_bench_section(bench_rows: Sequence[BenchRow]) -> str` _(internal)_ — The public bench section: token chart plus a per-run table, no dates.
- `render_bench_html(bench_rows: Sequence[BenchRow]) -> str` — The public bench page: token chart plus a per-run table, no dates.
- `_campaigns_section(campaigns: Sequence[Campaign]) -> str` _(internal)_ — The public campaigns table: agent A/B verdicts, no dates.
- `render_campaigns_html(campaigns: Sequence[Campaign]) -> str` — The public campaigns page: verdicts table plus experiment description.
- `render_public_html(rows: list[PrRow]) -> str` — The public index page: by-version charts, per-PR numbers, section links.
- `public_payload(rows: list[PrRow], *, schema: int, bench_rows: Sequence[BenchRow] = (), campaigns: Sequence[Campaign] | None = None) -> dict[str, Any]` — The public page's rows as JSON: no keys, names or dates.
- `public_files(rows: list[PrRow], *, schema: int, forge_repo_id: str | None, bench_rows: Sequence[BenchRow] = (), campaigns: Sequence[Campaign] | None = None) -> dict[str, str]` — The public page and data, in one shared scrambled order.
- `write_files(files: Mapping[str, str], dest: Path) -> list[Path]` — Write *files* into *dest*, creating it.
- `pages_url(slug: str) -> str` — Where GitHub Pages serves a project repo.
- `enable_pages_command(slug: str) -> str` — The one-time ``gh`` command serving *slug*'s ``main`` with Pages.
- `check_maintainer(slug: str, runner: Runner, cwd: Path) -> None` — Refuse anyone but forge's maintainer, and any repo they do not own.
- `check_target(slug: str, runner: Runner, cwd: Path) -> None` — Refuse a repo that is private or not administered by the ``gh`` user.
- `check_tracked(clone: Path) -> None` — Refuse a clone tracking any file publish does not write, or off ``main``.
- `_commit_and_push(clone: Path, files: Mapping[str, str]) -> bool` _(internal)_ — Write the page files into *clone*, commit and push when anything changed.
- `publish(slug: str, files: Mapping[str, str], *, runner: Runner = run_command, workdir: Path | None = None) -> Published` — Check *slug*, then push *files* to its ``main``.

## `forge.pr_metrics_report`

> _Reading the ``forge-metrics`` database back: report, HTML page, export._

- `usage_values(usage: TokenUsage) -> tuple[int, ...]` — *usage* in :data:`TOKEN_COLUMNS` order.
- `short_repo(repo_id: str) -> str` — How a repo shows: an id cut to :data:`SHORT_ID`, a word label whole.
- `class PrRow` — One recorded PR with its tokens, as the report and export read it.
  - `total_tokens(self) -> int` — Every agent's tokens summed, cache reads included.
  - `new_tokens(self) -> int` — Every agent's tokens not served from cache.
  - `cache_share(self) -> float | None` — Cache reads as a share of all tokens; ``None`` with no tokens.
  - `changed_lines(self) -> int` — Lines added plus removed.
  - `label(self) -> str` — ``<merge day> <short repo id>#<ordinal>``: names the PR without names.
- `load_rows(conn: sqlite3.Connection, *, last: int | None = None, repo_prefix: str = '') -> list[PrRow]` — Recorded PRs, oldest merge first.
- `_fmt_s(seconds: float | None) -> str` _(internal)_ — Seconds as ``1h05``, ``12m`` or ``-``.
- `_top_helpers(row: PrRow, count: int = 2) -> str` _(internal)_ — The costliest helper types of a PR by new tokens, ``type 12k`` each.
- `_per_line(row: PrRow) -> float | None` _(internal)_ — New (uncached) tokens per changed line; ``None`` without either.
- `trend_lines(rows: list[PrRow]) -> list[str]` — Compare the older and newer half of *rows* on median cost.
- `_fmt_median(value: float) -> str` _(internal)_ — A median for the trend line: compact tokens, or one decimal when small.
- `render_report(rows: list[PrRow]) -> str` — The terminal report: one line per PR, then the trend.
- `_cells(row: PrRow) -> dict[str, str]` _(internal)_ — One PR's report cells, shared by the terminal table and the page.
- `_bar_chart(rows: list[PrRow]) -> str` _(internal)_ — An inline SVG bar chart of new tokens per PR, main session vs helpers.
- `class VersionStats` — Medians for one (forge version, repo) group of PRs.
- `version_name(row: PrRow) -> str` — The row's forge version, :data:`UNKNOWN_VERSION` when not recorded.
- `version_order(rows: list[PrRow]) -> list[str]` — The versions in *rows*, release order, :data:`UNKNOWN_VERSION` last.
- `repo_order(rows: list[PrRow]) -> list[str]` — Repo ids by first recorded PR: fixes each repo's colour.
- `_group_stats(group: list[PrRow]) -> VersionStats` _(internal)_ — Medians for one group; token medians over PRs with token data only.
- `version_stats(rows: list[PrRow]) -> dict[tuple[str, str], VersionStats]` — Medians per (forge version, repo id).
- `_version_chart(rows: list[PrRow], stats: dict[tuple[str, str], VersionStats], metric: Callable[[VersionStats], float | None], *, label: str, y_title: str) -> str` _(internal)_ — A per-version line chart, one series per repo.
- `version_changes(rows: list[PrRow]) -> list[Change]` — Days a repo's merged PRs moved to a different forge version.
- `_time_chart(rows: list[PrRow]) -> str` _(internal)_ — New tokens per PR by merge day, one dot per PR, version changes marked.
- `_fmt_cell(value: float | None, fmt: Callable[[float], str]) -> str` _(internal)_ — A table median, ``-`` when unknown.
- `_version_table(rows: list[PrRow], stats: dict[tuple[str, str], VersionStats]) -> str` _(internal)_ — Version by repo table of counts and medians.
- `_repo_legend(rows: list[PrRow]) -> str` _(internal)_ — Legend naming each repo's colour by short id.
- `version_section(rows: list[PrRow], *, over_time: bool = True) -> str` — The by-version charts and table.
- `pr_cells(row: PrRow) -> str` — One PR's number cells, from ``tokens`` to top helpers.
- `html_page(title: str, intro: str, body: str) -> str` — The self-contained page shell: inline style, nothing fetched.
- `render_html(rows: list[PrRow]) -> str` — One self-contained HTML page: charts, tables and trend, nothing fetched.
- `token_dict(row: PrRow) -> dict[str, dict[str, int]]` — *row*'s tokens as ``agent type → column → count``.
- `export_payload(rows: list[PrRow], *, schema: int) -> dict[str, Any]` — The stored rows as they are: already anonymised, so nothing is dropped.
- `class BenchRow` — One recorded benchmark run with its tokens.
  - `new_tokens(self) -> int` — Every agent's tokens not served from cache.
  - `cache_share(self) -> float | None` — Cache reads as a share of all tokens; ``None`` with no tokens.
- `_fact(value: int | None) -> bool | None` _(internal)_ — A stored ``0`` / ``1`` fact as a bool.
- `load_bench_rows(conn: sqlite3.Connection, *, task: str | None = None) -> list[BenchRow]` — Recorded benchmark runs, oldest first.
- `bench_row_json(row: BenchRow) -> dict[str, Any]` — *row* as a results-file entry: its fields, tokens per agent type.
- `_json_int(value: object) -> int` _(internal)_ — A JSON count as int, ``0`` for anything else.
- `_json_opt(value: object, kind: type[_JsonT]) -> _JsonT | None` _(internal)_ — *value* when it is of *kind* (a bool is never an int or float), else None.
- `bench_row_from_json(run_id: str, entry: dict[str, Any]) -> BenchRow` — A results-file entry back as a :class:`BenchRow`; bad values dropped.
- `_median(values: list[float | None]) -> float | None` _(internal)_ — The median of the known values.
- `_count(values: list[bool | None]) -> str` _(internal)_ — ``true/known`` for one fact across runs.
- `_version_key(version: str) -> tuple[int, int, int] | tuple[float]` _(internal)_ — Sort key putting versions in release order, unknown shapes last.
- `_bench_line(version: str, runs: list[BenchRow]) -> str` _(internal)_ — One version's medians and fact counts for one task.
- `render_bench_report(rows: list[BenchRow]) -> str` — Per task, each version's runs side by side: medians and fact counts.
- `render_bench_html(rows: list[BenchRow]) -> str` — The bench report as one self-contained page, every value escaped.

## `forge.pr_plan`

> _forge-pr-plan — deterministic finalization-path decision for the ``/forge-pr`` skill._

- `class PrPlan` — The finalization plan for one classification run.
- `class WrapupFreshness` — Whether a PR's newest posted wrap-up still describes its head.
- `_changed_paths(root: Path, diff_range: str, pathspec: list[str] | None = None) -> list[str]` _(internal)_ — Return the repo-relative paths changed across *diff_range*.
- `added_paths(root: Path, diff_range: str) -> list[str]` — Return the new paths across *diff_range* (``--diff-filter=ACR``).
- `_line_count(root: Path, diff_range: str, pathspec: list[str] | None = None) -> int` _(internal)_ — Return insertions + deletions across *diff_range*.
- `gh_pr_view(pr_number: int, json_fields: str, *, repo: str | None = None) -> dict[str, object] | None` — Return ``gh pr view N --json <fields>`` decoded, or ``None``.
- `_newest_header(comments: list[dict[str, object]], extractor: Callable[[str], list[str]]) -> str | None` _(internal)_ — Return the first header value of the newest comment carrying one.
- `_newest_header_sha(comments: list[dict[str, object]]) -> str | None` _(internal)_ — Return the header ``verified-at:`` SHA of the newest comment carrying one.
- `_newest_header_base(comments: list[dict[str, object]]) -> str | None` _(internal)_ — Return the header ``verified-base:`` branch of the newest comment carrying one.
- `_latest_verified_sha(pr_number: int) -> str | None` _(internal)_ — Return the newest ``verified-at:`` SHA among the PR's comments.
- `_unpushed_count(head_ref: str) -> int` _(internal)_ — Return how many commits HEAD has beyond the PR branch's upstream.
- `_local_rework_note(head_ref: str) -> str` _(internal)_ — Return the unpushed-rework clause when the PR branch has unpushed commits.
- `wrapup_freshness(pr_number: int, *, repo: str | None = None) -> WrapupFreshness` — Compare the PR's newest ``verified-at:`` SHA and base against its current state.
- `_try_delta(root: Path, pr_number: int | None, reasons: list[str], branch_paths: list[str]) -> bool` _(internal)_ — Evaluate delta-mode eligibility, appending the trail to *reasons*.
- `classify(root: Path, base: str, pr_number: int | None) -> PrPlan` — Classify the current branch's finalization path.
- `_write_evidence(root: Path, base: str, plan: PrPlan, pr_number: int | None) -> None` _(internal)_ — Write the review evidence pack; a failure is logged, never raised.
- `_resolve_repo(repo_arg: str | None) -> str | None` _(internal)_ — Resolve ``owner/repo`` from *repo_arg* or the checkout's origin remote.
- `main(argv: list[str] | None = None) -> int` — Run the finalization-path classifier (or the freshness check) and emit JSON.

## `forge.pr_ready`

> _forge-pr-ready — mark a PR ready only when its verification evidence is posted._

- `_head_sha(root: object) -> str | None` _(internal)_ — Return the checkout's full HEAD sha, or ``None`` outside a checkout.
- `_gate(pr_number: int, head: str) -> str | None` _(internal)_ — Return why readying PR *pr_number* is refused, or ``None`` when allowed.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the argument parser.
- `main() -> int` — Entry point for ``forge-pr-ready``.

## `forge.pr_review_comments`

> _forge-pr-review-comments — read a PR's review comments in full._

- `unreplied_ids(comments: list[dict[str, object]]) -> list[int]` — Return the ids of top-level review comments nobody has replied to.
- `_fetch(pr_number: int) -> list[dict[str, object]] | None` _(internal)_ — Return the full listing, logging why when there is none.
- `_cmd_list(pr_number: int) -> int` _(internal)_ — Print every review comment, one JSON object per line.
- `_cmd_unreplied(pr_number: int) -> int` _(internal)_ — Print the ids of unreplied top-level review comments.
- `main(argv: list[str] | None = None) -> int` — Dispatch ``list`` / ``unreplied``.

## `forge.pr_squash_comment`

> _forge-pr-squash-comment — post the squash-merge message and keep it last._

- `_check_title(title: str) -> list[str]` _(internal)_ — Return the conventional-commit problems with *title*.
- `_check_bullets(bullets: list[str]) -> list[str]` _(internal)_ — Return the over-cap count problem and one problem per bad bullet.
- `min_bullet_warning(bullets: list[str]) -> str | None` — Return the advisory for a message under the bullet floor, or ``None``.
- `_word_total(title: str, bullets: list[str]) -> int` _(internal)_ — Count whitespace-split words across the title and every bullet.
- `_preview(text: str) -> str` _(internal)_ — Shorten one message part to a printable first line for the breakdown.
- `_word_breakdown(title: str, bullets: list[str]) -> list[str]` _(internal)_ — Render one indented line per message part: label, word count, preview.
- `long_bullet_warning(bullets: list[str]) -> str | None` — Return the warning naming bullets past the per-bullet ceiling.
- `word_cap_warning(title: str, bullets: list[str]) -> str | None` — Return the warning for a message over its ceiling, or ``None``.
- `parse_coverage(bullet: str) -> tuple[frozenset[int], str]` — Split a bullet into the fragment items it claims and its own text.
- `_parse_spec(spec: str) -> set[int]` _(internal)_ — Return the indices a claim's ``1,4-6`` body names.
- `_index(piece: str) -> int | None` _(internal)_ — Return *piece* as a fragment index, or ``None`` when it is not one.
- `_pr_fragment_items() -> tuple[list[str], str | None]` _(internal)_ — Return the bullets this branch's changelog fragment delivers.
- `_check_coverage(claims: list[frozenset[int]], items: list[str]) -> list[str]` _(internal)_ — Refuse a message that leaves part of the merge undescribed.
- `_check_attribution(title: str, bullets: list[str]) -> list[str]` _(internal)_ — Return the Claude / AI attribution problem per FOUNDATION §2 (shared gate).
- `build_body(title: str, bullets: list[str]) -> str` — Build the GitHub comment body around a validated message.
- `validate(title: str, bullets: list[str], *, claims: list[frozenset[int]] | None = None, fragment_items: list[str] | None = None) -> list[str]` — Return every FOUNDATION §6 rule the message breaks.
- `_require_wrapup_present(pr_number: int) -> str | None` _(internal)_ — Return why the squash comment may not post on *pr_number*, or ``None``.
- `_list_squash_comments(pr_number: int) -> list[dict[str, object]] | None` _(internal)_ — Return this CLI's own comments on *pr_number*, oldest first.
- `_latest_activity_at(pr_number: int) -> str | None` _(internal)_ — Return the newest timestamp across every comment surface of a PR.
- `sync_pr_title(pr_number: int, title: str) -> bool` — Force the PR title to match the squash title.
- `_prune(superseded: list[dict[str, object]] | None) -> None` _(internal)_ — Delete the squash comments a fresh post has replaced.
- `post_squash_comment(pr_number: int, body: str) -> int` — Post *body*, then delete the squash comments it supersedes.
- `ensure_last(pr_number: int) -> int` — Re-post the existing squash comment so it is the newest again.
- `_repost_existing(pr: int) -> int` _(internal)_ — Re-post the existing squash comment so it is the newest again.
- `_emit_warnings(title: str, bullets: list[str]) -> None` _(internal)_ — Print every advisory warning the body earns, one per line.
- `_dry_run(title: str, body: str, bullets: list[str]) -> int` _(internal)_ — Print the wrapped body to stdout and the word counts to stderr.
- `main() -> int` — Validate the body, post it (or print it), and keep it last.

## `forge.pr_watch`

> _forge-pr-watch — wait for a PR event a session must act on._

- `_resolve_repo(root: Path, repo_arg: str | None) -> str | None` _(internal)_ — Return ``owner/repo``, from *repo_arg* or the checkout's origin remote.
- `_gh(*args: str, timeout: int = GH_TIMEOUT_S) -> subprocess.CompletedProcess[str]` _(internal)_ — Run a ``gh`` command, raising on failure.
- `arming_check(repo: str, pr: int) -> list[str]` — Verify every signal the wait needs is parseable.
- `_check_gh_present(failures: list[str]) -> bool` _(internal)_ — Append a failure when gh is missing; return whether gh is usable.
- `_check_gh_auth(failures: list[str]) -> None` _(internal)_ — Append a failure when gh auth is not logged in.
- `_check_pr_view(repo: str, pr: int, failures: list[str]) -> None` _(internal)_ — Parse one full gh pr view and append failures for missing signals.
- `class PollOutcome` — One poll's alerts plus the state the loop decides from.
- `_review_feedback(repo: str, pr: int) -> list[dict[str, object]]` _(internal)_ — Return inline review comments and review bodies, comment-shaped.
- `_all_comments(view: dict[str, object]) -> list[dict[str, object]]` _(internal)_ — Return the comment rows a view carries.
- `_take_fresh(comments: Sequence[dict[str, object]], seen: set[str]) -> list[dict[str, object]]` _(internal)_ — Return the *comments* not in *seen*, and add all of them to it.
- `_ignored_comment_alerts(pr: int, view: dict[str, object], seen: set[str], *, first_poll: bool, policy: CommentPolicy = _DEFAULT_POLICY) -> list[str]` _(internal)_ — Return record-only lines for an ignored author's comments and approvals.
- `_comment_alerts(pr: int, view: dict[str, object], seen: set[str], *, first_poll: bool, policy: CommentPolicy = _DEFAULT_POLICY) -> list[str]` _(internal)_ — Return alerts for comments and approvals not seen on an earlier poll.
- `_poll_once(repo: str, pr: int, seen_comments: set[str], *, first_poll: bool, policy: CommentPolicy = _DEFAULT_POLICY) -> PollOutcome` _(internal)_ — Run one poll cycle over all five signals.
- `_stack_parent(repo: str, base_ref: str) -> bool` _(internal)_ — Return whether *base_ref* is another open PR's head branch.
- `_state_alerts(pr: int, view: dict[str, object], *, stack_child: bool = False) -> list[str]` _(internal)_ — Return alerts for the PR's state and mergeable fields.
- `_one_line(text: str) -> str` _(internal)_ — Flatten a GitHub-supplied string to one printable line.
- `_ci_alerts(repo: str, pr: int, *, stack_child: bool = False, base_ref: str = '') -> list[str]` _(internal)_ — Return CI-failure alerts from ``gh pr checks``.
- `_staleness_alerts(repo: str, pr: int) -> list[str]` _(internal)_ — Return a wrap-up-staleness alert when the freshness verdict is stale.
- `_auto_detect_pr(root: Path, repo: str) -> int | None` _(internal)_ — Find the open PR for the current branch.
- `_pid_alive(pid: int) -> bool` _(internal)_ — Return whether a process with *pid* is running.
- `_acquire_watch_lock(lock_path: Path) -> bool` _(internal)_ — Take the single-instance lock for a PR wait, reclaiming a stale one.
- `_release_watch_lock(lock_path: Path) -> None` _(internal)_ — Release the lock if this process still holds it.
- `_nothing_happened(pr: int, seconds: float, polls: int, failed_polls: int, detail: str = '') -> str` _(internal)_ — Render the bound-expired line, telling a blind wait from a quiet one.
- `class WatchRun` — What one watch carries across its windows.
- `await_events(repo: str, pr: int, window: tuple[int, int], log_path: Path, run: WatchRun | None = None) -> tuple[int, list[str]]` — Poll until something happens that a session must hear, then stop.
- `_args_valid(args: argparse.Namespace) -> bool` _(internal)_ — Report whether the wait's own numbers can produce a wait at all.
- `_resolve_target(args: argparse.Namespace) -> tuple[Path, str, int] | None` _(internal)_ — Resolve the checkout, repo slug and PR this wait is for.
- `cmd_await(args: argparse.Namespace) -> int` — Wait for the first event on a PR worth telling a session about.
- `_watch_until(args: argparse.Namespace, repo: str, pr: int, log_path: Path, *, policy: CommentPolicy = _DEFAULT_POLICY) -> int` _(internal)_ — Wait in windows until something happens, or the total runs out.
- `_deliver(lines: list[str]) -> None` _(internal)_ — Write the watch's result to stdout, as quoted data.
- `cmd_digest(args: argparse.Namespace) -> int` — Report what past waits logged, including what never woke a session.
- `_prune_settled_logs(root: Path, logs: list[Path]) -> None` _(internal)_ — Delete the log and cursor of every PR that has merged or closed.
- `_stack_order(prs: list[dict[str, object]]) -> list[dict[str, object]]` _(internal)_ — Order open PRs so every parent precedes its stacked children.
- `cmd_stack(args: argparse.Namespace) -> int` — List the open-PR stack in dependency order with per-PR state.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — The CLI surface.
- `main(argv: Sequence[str] | None = None) -> int` — Entry point for ``forge-pr-watch``.

## `forge.pr_watch_comments`

> _Which PR comments may wake a wait, and how a waking one is described._

- `normalise_login(login: str) -> str` — Fold a login so every spelling GitHub uses for one account is equal.
- `comment_author(comment: dict[str, object]) -> str` — Return a comment's author login as GitHub spelled it.
- `_forge_marker(comment: dict[str, object]) -> str | None` _(internal)_ — Find the forge marker a comment's body carries.
- `_no_lookup(_login: str) -> bool | None` _(internal)_ — Answer "unknown", for a policy with no repository to ask.
- `class CommentPolicy` — Decides which comments are nobody's review.
  - `can_write(self, comment: dict[str, object]) -> bool | None` — Return whether the author can write to the repository.
  - `is_forge(self, comment: dict[str, object]) -> bool` — Return whether *comment* is one forge posted itself.
  - `is_ignored(self, comment: dict[str, object]) -> bool` — Return whether the consumer asked not to be woken by this author.
- `_repo_runner(repo: str) -> Callable[..., str | None]` _(internal)_ — Return a ``gh api`` runner bound to *repo* instead of the checkout.
- `load_policy(root: Path, repo: str) -> CommentPolicy` — Build the policy for one wait from the checkout's config.
- `_who(comment: dict[str, object], note: str = '') -> str` _(internal)_ — Name a comment's author and their association, for an alert line.
- `describe_comments(comments: Sequence[dict[str, object]]) -> str` — Name who wrote *comments*, for the line that ends a wait.
- `is_approval(comment: dict[str, object]) -> bool` — Return whether *comment* is a review that approves the PR.
- `describe_approval(approval: dict[str, object], *, can_write: bool | None, head: str) -> str` — Say who approved which commit, and whether that settles anything.
- `_short(commit: str) -> str` _(internal)_ — Abbreviate a commit id for an alert line.

## `forge.pr_watch_log`

> _The alert log and comment cursor a PR wait leaves behind._

- `flatten(text: str, *, limit: int | None) -> str` — Flatten *text* to one printable line, optionally truncating it.
- `monitor_log_path(root: Path, pr: int) -> Path` — Return the log a PR's waits append their alerts to.
- `watch_lock_path(root: Path, pr: int) -> Path` — Return the single-instance lock a PR's wait holds while it runs.
- `append_alert(path: Path, line: str) -> None` — Append one alert to the PR's log, so ``digest`` can still read it.
- `alert_lines(path: Path) -> list[str]` — Return a log's alert lines, in order, without repeats.
- `seen_path(log_path: Path) -> Path` — Return the file holding the comment identities already accounted for.
- `load_seen(log_path: Path) -> set[str] | None` — Return the comment identities an earlier wait already accounted for.
- `save_seen(log_path: Path, seen: set[str]) -> None` — Record the comment identities accounted for, for the next wait.

## `forge.pr_wrapup`

> _forge-pr-wrapup — compose, validate and post the PR wrap-up, retiring older ones._

- `wrapup_names_head(wrapup_text: str, head_sha: str) -> bool` — Whether the wrap-up's OWN header names *head_sha*.
- `_split(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]` _(internal)_ — Split the body into its head and its ``## `` sections, in order.
- `_prior_art_block(head: list[str]) -> set[int]` _(internal)_ — Return the indexes of the ``prior-art-searched:`` block within *head*.
- `_summary_lines(head: list[str]) -> list[str]` _(internal)_ — Return the head's summary lines — the author's prose, nothing else.
- `_check_head(head: list[str]) -> list[str]` _(internal)_ — Validate the header contract and the shape of the summary.
- `_is_clean(body: list[str]) -> bool` _(internal)_ — Return whether a section reports a clean check (its first line says so).
- `_check_sections(sections: list[tuple[str, list[str]]]) -> list[str]` _(internal)_ — Validate presence and one-line shape of the required sections.
- `_count_words(head: list[str], sections: list[tuple[str, list[str]]]) -> int` _(internal)_ — Count the words the budget applies to (prose, not headers or evidence).
- `_warn_if_restating(head: list[str], sections: list[tuple[str, list[str]]]) -> None` _(internal)_ — Warn when a judgment slot asserts status a sibling section renders.
- `_length_problems(head: list[str], sections: list[tuple[str, list[str]]]) -> list[str]` _(internal)_ — Warn about a long wrap-up, or refuse one far past its ceiling.
- `_check_attribution(text: str) -> list[str]` _(internal)_ — Wrap the shared FOUNDATION §2 attribution gate as a violation list.
- `_warn_if_unlabelled(head: list[str]) -> None` _(internal)_ — Warn when a summary bullet opens with no outcome label.
- `validate_wrapup(text: str) -> list[str]` — Return every rule the wrap-up *text* breaks (empty means valid).
- `_check_no_squash_section(text: str) -> list[str]` _(internal)_ — Refuse a wrap-up that embeds the squash-merge message.
- `_collapse(existing: list[dict[str, object]], new_sha: str) -> int` _(internal)_ — Fold every earlier wrap-up into a ``<details>`` block, once.
- `post_wrapup(pr_number: int, body: str) -> int` — Post *body* as the PR's wrap-up, retiring the ones it supersedes.
- `_section_bounds(lines: list[str], title: str) -> tuple[int, int] | None` _(internal)_ — Return the ``(heading, end)`` line indexes of section *title*.
- `follow_up_refs(text: str) -> list[int]` — Return the issues the wrap-up's findings were deferred to or filed as.
- `refresh_sections(text: str, *, ci_status: str, issue_management: str) -> str` — Replace the CI Status and Issue Management bodies, leaving the rest as is.
- `_conflict_refusal(base: str, rerun: str) -> str` _(internal)_ — Return the refusal for a branch that conflicts with its base.
- `_behind_refusal(behind: int, base: str, rerun: str) -> str` _(internal)_ — Return the refusal for a branch that is behind its base.
- `base_sync_verdict(*, conflicting: bool, behind: int | None, emergency: bool, base: str, rerun: str) -> tuple[list[str], list[str]]` — Judge a branch against its base: the one rule create and post share.
- `post_gates(view: Mapping[str, object], verified_sha: str, *, behind: int | None, emergency: bool, verified_base: str | None = None) -> tuple[list[str], list[str]]` — Decide whether a wrap-up may be published on the PR as it is now.
- `_read_optional(path: Path | None) -> str | None` _(internal)_ — Read *path* when given.
- `_load_plan(root: Path, args: argparse.Namespace) -> tuple[str, tuple[str, ...], tuple[str, ...]]` _(internal)_ — Return the plan's ``(mode, reporters, reasons)``.
- `_code_quality(root: Path) -> str` _(internal)_ — Render Code Quality from the timing log and each log's freshness.
- `_ci_status(pr_number: int | None, view: Mapping[str, object] | None) -> str` _(internal)_ — Return the CI Status line for the PR as *view* shows it.
- `_branch_messages(root: Path, base_ref: str) -> str` _(internal)_ — Return the commit messages on HEAD since *base_ref*.
- `_also_closed(body: str, listed: list[int]) -> list[int]` _(internal)_ — Return issues the PR body closes in prose that *listed* omits.
- `_gather_inputs(root: Path, args: argparse.Namespace) -> ComposeInputs` _(internal)_ — Collect everything ``compose`` renders from.
- `_quarantine_wrapup(root: Path, reason: str) -> None` _(internal)_ — Park the previous wrap-up as ``pr_wrapup.stale.md`` with a header.
- `_cmd_compose(args: argparse.Namespace) -> int` _(internal)_ — Write ``code_health/pr_wrapup.md`` with slots for the author to fill.
- `_is_emergency_post(root: Path, text: str, pr: int) -> bool` _(internal)_ — Return whether *text* is the recorded emergency PR's own wrap-up.
- `_emit_post_notes(pr: int, view: dict[str, object], follow_ups: list[int]) -> None` _(internal)_ — Print what the caller should know once a wrap-up has posted.
- `_cmd_post(args: argparse.Namespace, text: str, path: Path) -> int` _(internal)_ — Gate, refresh, post and record a validated wrap-up.
- `_gate_post(root: Path, view: dict[str, object], text: str, pr: int) -> list[str]` _(internal)_ — Run the post gates, emit their notes and refusals, return the refusals.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Build the ``forge-pr-wrapup`` argument parser.
- `main(argv: list[str] | None = None) -> int` — Run ``compose``, ``validate`` or ``post``.

## `forge.pr_wrapup_compose`

> _pr_wrapup_compose — render a PR wrap-up's mechanical parts, with slots for judgment._

- `unlabelled_summary_bullets(body: list[str]) -> list[str]` — Return summary bullets that open with no known label.
- `word_budget(findings: int) -> int` — Return the wrap-up's word target for *findings* findings sections.
- `class ComposeError` — Raised when the inputs cannot yield an honest wrap-up (evidence missing).
- `slot(name: str, hint: str = '') -> str` — Return the fill-in marker line for slot *name*.
- `class ComposeInputs` — Everything a wrap-up is rendered from, gathered by the caller.
- `_report_line(report_text: str, head_sha: str) -> str | None` _(internal)_ — Return a clean report's PASS line, or ``None`` when it has findings.
- `_reporter_body(reporter: str, inputs: ComposeInputs) -> list[str]` _(internal)_ — Render one reporter section's body lines.
- `_recommendation(inputs: ComposeInputs) -> str` _(internal)_ — Render the one-line Recommendation, or its slot.
- `_check_evidence(inputs: ComposeInputs) -> None` _(internal)_ — Refuse inputs that would make the wrap-up claim unverified evidence.
- `render_wrapup(inputs: ComposeInputs) -> str` — Render the wrap-up markdown with fill-in slots for judgment.
- `_code_quality_rows(timing_log: str, verdicts: Mapping[str, str]) -> tuple[list[str], set[str], int]` _(internal)_ — Classify the timing log's step rows for the Code Quality line.
- `_pytest_part(pytest_line: str | None, pytest_verdict: str | None) -> str` _(internal)_ — Render the pytest part of the Code Quality line.
- `render_code_quality(timing_log: str | None, verdicts: Mapping[str, str], expected_steps: Sequence[str], *, pytest_line: str | None, pytest_verdict: str | None) -> str` — Render the one-line Code Quality status, by exception.
- `pytest_summary_line(log_text: str | None) -> str | None` — Return the last pytest summary fragment in *log_text*.
- `_code_span(text: str) -> str` _(internal)_ — Return *text* as one markdown inline code span it cannot close.
- `_entry_name(entry: Mapping[str, object]) -> str` _(internal)_ — Return a rollup entry's display name as inert inline code.
- `_name_list(names: Sequence[str]) -> str` _(internal)_ — Join display names, listing at most ``_NAMES_SHOWN`` of them.
- `_skipped(entry: Mapping[str, object]) -> bool` _(internal)_ — Return whether a rollup entry concluded without executing.
- `rollup_not_run(rollup: Sequence[Mapping[str, object]]) -> bool` — Return whether checks were reported but none of them executed.
- `summarize_rollup(rollup: Sequence[Mapping[str, object]], *, is_draft: bool = False) -> str` — Summarize ``gh pr view --json statusCheckRollup`` as one status line.
- `render_issue_management(closing_refs: Sequence[int], *, pr_body_checked: bool, pr_named: bool, also_closed: Sequence[int] = (), follow_ups: Sequence[int] = ()) -> str` — Render the Issue Management line from the closing keywords found.
- `unfilled_slots(text: str) -> list[str]` — Return the names of every fill-in slot still in *text*.
- `evidence_fence(block: str) -> str` — Return only the fenced part of a ``run_gate_evidence`` block.

## `forge.precommit`

> _forge-precommit — pre-commit dispatcher CLI._

- `_color(code: str) -> str` _(internal)_ — Return *code* if stdout is a TTY, else an empty string.
- `class StepResult` — Outcome of a single pre-commit step.
- `class StepDef` — A registry entry: a step's name, function, default state, and content class.
- `parse_blocking(raw: object, *, default: bool, where: str) -> bool` — Resolve a ``blocking`` setting to whether the step fails the commit.
- `_step_is_blocking(repo_root: Path, step: str, *, default: bool) -> bool` _(internal)_ — Return whether *step* must fail the commit, per its config.
- `_forge_step_config(repo_root: Path, step: str) -> dict[str, object]` _(internal)_ — Return the ``[tool.forge.<step>]`` table, or ``{}`` when absent.
- `_resolve_scope(repo_root: Path, step: str) -> str` _(internal)_ — Resolve a step's file-selection scope: per-step override → global → ``"all"``.
- `_resolve_argv(cmd: list[str]) -> list[str]` _(internal)_ — Resolve *cmd*'s executable from the running install/env first.
- `_run(cmd: list[str], cwd: Path) -> tuple[bool, str]` _(internal)_ — Run *cmd* (resolved via :func:`_resolve_argv`) and capture output.
- `_declared_scripts(repo_root: Path) -> tuple[str, set[str]] | None` _(internal)_ — Return ``(package_name, declared [project.scripts] names)`` or ``None``.
- `missing_console_scripts(repo_root: Path) -> list[str]` — Declared ``[project.scripts]`` names not registered as console scripts.
- `_forge_scripts_pin_drift(repo_root: Path) -> tuple[str, str] | None` _(internal)_ — Return ``(pinned, installed)`` when forge-scripts is pinned ahead of install.
- `step_auto_rebuild(repo_root: Path) -> StepResult` — Reinstall a stale editable install before ``env_sync`` blocks the commit.
- `_check_clone_identity(repo_root: Path) -> StepResult | None` _(internal)_ — Block when the editable install on ``PATH`` was built from another clone.
- `_check_hook_sidecar(repo_root: Path) -> StepResult | None` _(internal)_ — Block when the git hooks were last written by an older forge than the install.
- `_env_sync_precheck(repo_root: Path) -> StepResult | None` _(internal)_ — Return the result that ends ``env_sync`` early, or ``None`` to continue.
- `_emergency_skip(repo_root: Path, step_name: str) -> StepResult | None` _(internal)_ — Stand this step down while an emergency sentinel is armed.
- `step_env_sync(repo_root: Path) -> StepResult` — Fail fast when the local install is stale vs the repo's declared CLIs.
- `step_ruff(repo_root: Path) -> StepResult` — Run ``fix-forge-ruff`` — owns the ruff phase end-to-end.
- `step_docstrings(repo_root: Path) -> StepResult` — Run ``verify-forge-docstrings`` over the resolved scope.
- `step_docstring_coverage(repo_root: Path) -> StepResult` — Run ``verify-forge-docstring-coverage`` — full-codebase % reporter.
- `step_test_naming(repo_root: Path) -> StepResult` — Run ``verify-forge-test-naming`` over the resolved scope.
- `step_repo_structure(repo_root: Path) -> StepResult` — Run ``verify-forge-repo-structure``; hard-fail if missing (FOUNDATION §2).
- `step_intake_check(repo_root: Path) -> StepResult` — Validate the intake entries — ``forge-intake check``, in process.
- `step_agent_word_cap(repo_root: Path) -> StepResult` — Fail the hook when any agent/skill doc exceeds the HARD word cap.
- `step_agent_design_check(repo_root: Path) -> StepResult` — Run delegation-marker + semantic checks on changed agent/skill files.
- `_changed_agent_files(repo_root: Path) -> list[Path] | None` _(internal)_ — Return agent/skill files changed vs the merge base.
- `step_commit_types_parity(repo_root: Path) -> StepResult` — Run ``forge-gen-commit-types --check`` — managed-block parity guard.
- `step_config_doc_check(repo_root: Path) -> StepResult` — Run ``forge-gen-config-doc --check`` — config-doc key-table drift guard.
- `_run_gen_check(repo_root: Path, doc: str) -> tuple[bool, str]` _(internal)_ — Run *doc*'s generator with ``--check`` from the running forge install.
- `step_c4(repo_root: Path) -> StepResult` — Run ``forge-gen-c4 --check`` — C4 model + README-block drift guard.
- `step_design_gate(repo_root: Path) -> StepResult` — Run ``forge-design-gate --changed`` — C4-model design-gate enforcement.
- `_design_document_skip(repo_root: Path, name: str, directory: str) -> StepResult | None` _(internal)_ — Return the skipped result of a design-document step, if it skips.
- `step_design_requirements(repo_root: Path) -> StepResult` — Run ``forge-design requirements`` — requirement-file form check (opt-in).
- `step_design_records(repo_root: Path) -> StepResult` — Run ``forge-design records --context commit`` — record check (opt-in).
- `step_api_digest_check(repo_root: Path) -> StepResult` — Run ``forge-gen-api-digest --check`` — api-digest drift guard (opt-in).
- `step_cli_reference_check(repo_root: Path) -> StepResult` — Run ``forge-gen-cli-reference --check`` — cli-reference drift guard (opt-in).
- `step_foundation_md_check(repo_root: Path) -> StepResult` — Verify ``FOUNDATION.md`` reproduces the installed foundation (opt-in).
- `_count_pip_audit_advisories(output: str) -> int` _(internal)_ — Count advisory ID occurrences in a ``pip-audit`` text-mode output.
- `_pip_audit_scan_age_hours(repo_root: Path) -> float | None` _(internal)_ — Return how long ago the last CVE scan ran.
- `_reuse_reason_hours(cfg: dict, age: float) -> str | None` _(internal)_ — Return why an hours-cadence scan may be reused, or ``None`` to scan.
- `_reuse_reason_branch(repo_root: Path) -> str | None` _(internal)_ — Return why a branch-cadence scan may be reused, or ``None`` to scan.
- `_pip_audit_reuse_reason(repo_root: Path) -> str | None` _(internal)_ — Decide whether this commit can reuse the previous CVE scan.
- `step_pip_audit(repo_root: Path) -> StepResult` — Run ``pip-audit --skip-editable`` and report findings as non-blocking.
- `_reused_pip_audit(repo_root: Path, *, blocking: bool) -> StepResult | None` _(internal)_ — Return the previous scan's result when this commit may reuse it.
- `_pip_audit_result(data: dict, *, blocking: bool, notice: str = '') -> StepResult` _(internal)_ — Build the pip_audit result from parsed scan data.
- `_write_audit_sidecar(repo_root: Path, data: dict) -> None` _(internal)_ — Persist pip-audit's parsed JSON to the shared sidecar.
- `step_cve_usage(repo_root: Path) -> StepResult` — Run ``verify-forge-cve-usage`` — the usage-scoped second stage on pip_audit.
- `step_workflow_injection(repo_root: Path) -> StepResult` — Run ``verify-forge-workflow-injection`` — block unsafe ``run:`` interpolation.
- `step_cli_wiring(repo_root: Path) -> StepResult` — Run ``verify-forge-cli-wiring`` — assert every script has a real caller.
- `_cli_wiring_enabled(repo_root: Path) -> bool` _(internal)_ — Return True when the repo has opted into the cli_wiring check.
- `step_agent_doc(repo_root: Path) -> StepResult` — Run ``verify-forge-agent-doc`` — keep a hand-maintained agent doc in sync.
- `_cfg_str_list(cfg: dict[str, object], key: str, default: list[str]) -> list[str]` _(internal)_ — Return a ``[tool.forge.*]`` list-valued key narrowed to ``list[str]``.
- `step_doctest(repo_root: Path) -> StepResult` — Run ``pytest --doctest-modules`` over docstring examples (opt-in).
- `_typecheck_file_set(repo_root: Path) -> str` _(internal)_ — Return the configured ``[tool.forge.typecheck].file_set`` mode.
- `_typecheck_include_tests(repo_root: Path) -> bool` _(internal)_ — Return whether typecheck scans test dirs alongside source dirs.
- `_validate_overrides(repo_root: Path, *, blocking: bool) -> dict[str, bool]` _(internal)_ — Check every subtree override's shape, before anything is selected.
- `_override_groups(repo_root: Path, files: tuple[str, ...], *, blocking: bool, warn_unused: bool) -> tuple[tuple[bool, tuple[str, ...]], ...]` _(internal)_ — Group *files* by the effective blocking their subtree override sets.
- `class TypecheckSelection` — What the type checker will look at, and why it might be nothing.
- `resolve_typecheck_selection(repo_root: Path) -> TypecheckSelection` — Resolve what the type checker checks, as one linear narrowing.
- `_file_set_for_step(repo_root: Path, step: str) -> list[str] | None` _(internal)_ — Return the exact paths *step* would hand its tool, or ``None``.
- `step_typecheck(repo_root: Path) -> StepResult` — Run pyrefly over the resolved scope (opt-in).
- `step_doc_consistency(repo_root: Path) -> StepResult` — Run ``verify-forge-doc-consistency`` — doc claims vs repo state (opt-in).
- `step_regen_docs(repo_root: Path) -> StepResult` — Keep the generated docs fresh: regenerate what the commit feeds.
- `class _RegenOutcome` _(internal)_ — What one regen_docs pass (check or generate) produced.
- `_check_docs(repo_root: Path, decisions: list[RegenDecision]) -> _RegenOutcome` _(internal)_ — Verify, never write, the docs this commit needs rebuilt but does not feed.
- `_generate_docs(repo_root: Path, decisions: list[RegenDecision]) -> _RegenOutcome` _(internal)_ — Regenerate and stage the docs this commit feeds.
- `_cli_reference_lost_sections(repo_root: Path) -> list[str]` _(internal)_ — Return the CLI sections ``HEAD`` documents that the worktree doc lacks.
- `_held_cli_reference(repo_root: Path, *, stale: bool, built: list[str]) -> str` _(internal)_ — Decide whether a stale-install cli-reference must be held back.
- `install_refresh_hint(repo_root: Path) -> str` — Name the command that refreshes this repo's install.
- `_vendored_documented_hashes(repo_root: Path) -> dict[str, str]` _(internal)_ — Parse ``VENDORED.md`` into a ``{filename: sha256}`` map.
- `_sha256_file(path: Path) -> str` _(internal)_ — Return *path*'s SHA-256 hex digest, read in 64 KiB chunks.
- `step_vendored_integrity(repo_root: Path) -> StepResult` — Verify each vendored ``data/*.js`` blob matches its ``VENDORED.md`` hash.
- `_changelog_blocking(repo_root: Path) -> bool` _(internal)_ — Return whether the changelog steps block the commit (default yes).
- `_tag_only_on_base(repo_root: Path, tag: str, base_branch: str) -> bool` _(internal)_ — Return whether *tag* is reachable from the base branch but not HEAD.
- `_added_fragment_body(repo_root: Path, added: list[str]) -> str | None` _(internal)_ — Return the body of the one fragment this branch adds, or ``None``.
- `_fragment_brevity_advisory(body: str | None) -> str` _(internal)_ — Return a brevity advisory for this branch's fragment, or "".
- `_fragment_brevity_errors(body: str | None) -> list[str]` _(internal)_ — Return the gate's refusal when a bullet has become prose, or [].
- `_changelog_version_skip_gate(repo_root: Path) -> StepResult | None` _(internal)_ — Check all skip conditions for changelog_version step.
- `step_changelog_version(repo_root: Path) -> StepResult` — Gate ``CHANGELOG.md`` release headings against git tags (opt-in).
- `_changelog_updated_skip_gate(repo_root: Path, cfg: config.ForgeConfig) -> StepResult | None` _(internal)_ — Check all skip conditions for changelog_updated step.
- `_changelog_triggers(files: list[str], require: tuple[str, ...], exempt: tuple[str, ...]) -> list[str]` _(internal)_ — Return changed files that require a changelog entry.
- `_handle_fragment_mode(repo_root: Path, files: list[str], require: tuple[str, ...], exempt: tuple[str, ...]) -> StepResult` _(internal)_ — Handle fragment-mode changelog validation.
- `_handle_standard_mode(repo_root: Path, files: list[str], *, enforce: bool, require: tuple[str, ...], exempt: tuple[str, ...]) -> StepResult` _(internal)_ — Handle standard-mode changelog validation.
- `step_changelog_updated(repo_root: Path) -> StepResult` — Require a changelog entry alongside code changes (opt-in).
- `_write_log(repo_root: Path, result: StepResult) -> None` _(internal)_ — Persist *result*'s output to ``code_health/<name>.log``.
- `_step_marker(result: StepResult) -> str` _(internal)_ — Return *result*'s bare status marker (``SKIP``/``PASS``/``WARN``/``FAIL``).
- `_print_step_line(result: StepResult) -> None` _(internal)_ — Print a one-line status for *result* (SKIP/PASS/WARN/FAIL).
- `_format_timing_log(results: list[StepResult]) -> str` _(internal)_ — Render the per-step timing report for ``code_health/precommit_timing.log``.
- `timing_markers(text: str) -> dict[str, str]` — Return each step's marker from a ``precommit_timing.log`` body.
- `_validate_step_names(names: Sequence[str]) -> None` _(internal)_ — Raise ``ValueError`` listing any *names* that are not registered steps.
- `resolve_steps(repo_root: Path, *, skip: Sequence[str] = (), only: Sequence[str] = ()) -> list[StepDef]` — Resolve which steps to run, in registry order.
- `_untracked_in_reach(repo_root: Path, step: str, scope: str, untracked: list[str]) -> list[str]` _(internal)_ — Return the *untracked* files *step* would select if they were tracked.
- `_step_does_work(repo_root: Path, step: str) -> bool` _(internal)_ — Return whether an enabled *step* would do work rather than self-skip.
- `relevant_untracked_files(repo_root: Path, *, skip: Sequence[str] = (), only: Sequence[str] = ()) -> list[tuple[str, tuple[str, ...]]]` — List untracked files that an enabled step passed over, and which steps.
- `_untracked_note(untracked: Sequence[tuple[str, tuple[str, ...]]]) -> str` _(internal)_ — Return the one-line note naming untracked files some steps skipped.
- `_note_untracked_in_output(result: StepResult, untracked: Sequence[tuple[str, tuple[str, ...]]]) -> None` _(internal)_ — Append the per-step untracked line to *result*'s log output.
- `run_all(repo_root: Path | None = None, *, print_progress: bool = True, skip: Sequence[str] = (), only: Sequence[str] = (), untracked: Sequence[tuple[str, tuple[str, ...]]] | None = None) -> list[StepResult]` — Run the resolved step sequence in order and return their results.
- `_split_csv(values: Sequence[str]) -> list[str]` _(internal)_ — Flatten repeatable / comma-separated CLI values into a clean name list.
- `_capped(output: str) -> str` _(internal)_ — Return *output* trimmed to the shared evidence cap.
- `_echo_ci_output_enabled(repo_root: Path) -> bool` _(internal)_ — Return ``[tool.forge.precommit].echo_ci_output``, defaulting to ``True``.
- `_emit_human_summary(results: list[StepResult], *, untracked: Sequence[tuple[str, tuple[str, ...]]] = (), echo_ci_output: bool = True, timing_log: str = 'precommit_timing') -> None` _(internal)_ — Print the human-readable pre-commit summary (non-JSON mode).
- `_forced_steps(only: list[str]) -> Iterator[None]` _(internal)_ — Force explicitly named steps to run, then restore the environment.
- `_log_has_producer(stem: str, step_names: frozenset[str]) -> bool` _(internal)_ — Return whether something forge runs still writes ``<stem>.log``.
- `freshness_verdicts(root: Path) -> dict[str, str]` — Return each ``code_health/`` log's freshness verdict against the working tree.
- `verdict(root: Path) -> tuple[bool, list[str]]` — Return whether every enabled step passed on the current tree.
- `index_reading_steps() -> frozenset[str]` — Return the names of the steps judged against the index, not the tree.
- `_verdict_closing_line(*, tree_stale: bool, index_stale: list[str], failing: list[str], missing: list[str], unchecked: list[str]) -> str` _(internal)_ — Return the verdict's closing line, naming the cause of a FAIL.
- `_report_list_files(root: Path, only: list[str]) -> int` _(internal)_ — Print each selected step's file set, one ``<step>: <path>`` per line.
- `_report_freshness(only: list[str], *, as_json: bool) -> int` _(internal)_ — Report each ``code_health/`` log's freshness against the working tree.
- `_attempt_outcome(results: Sequence[StepResult]) -> str` _(internal)_ — Name a finished run's result for the continuation status panel.
- `_write_continuation_panel(outcome: str) -> None` _(internal)_ — Record this commit attempt in ``.plan/CONTINUATION.md``'s status panel.
- `_worktree_dirs(root: Path) -> tuple[str, str] | None` _(internal)_ — Return ``(common_dir, git_dir)`` when *root* is a linked worktree.
- `_sync_short_circuit(root: Path) -> int | None` _(internal)_ — Return the exit code for a merge/wip sync that skips the gate.
- `_read_only_report(args: argparse.Namespace) -> int | None` _(internal)_ — Run the read-only report selected by *args*' report flags, if any.
- `main() -> int` — CLI entry point.

## `forge.regen_docs`

> _Decide when the generated docs must be regenerated at commit time._

- `class RegenDecision` — What happens to one generated doc this commit, and why.
- `class RegenSignals` — What :func:`decide_regen` compares for one generated doc.
- `_rebuild_reason(rel: str, signals: RegenSignals) -> str | None` _(internal)_ — Return why *rel* needs a rebuild (first match wins), ``None`` if not.
- `decide_regen(rel: str, cli: str, signals: RegenSignals) -> RegenDecision` — Decide what happens to *rel* this commit.
- `record_path(repo_root: Path) -> Path | None` — Return this checkout's regeneration-record path, ``None`` outside git.
- `load_record(repo_root: Path) -> dict[str, dict[str, str]]` — Load the regeneration record for the checkout.
- `save_record(repo_root: Path, record: dict[str, dict[str, str]]) -> None` — Write the regeneration record atomically; a no-op outside git.
- `index_blobs(repo_root: Path) -> dict[str, str]` — Map every indexed path to its staged blob sha (one ``git ls-files -s``).
- `is_forge_repo(repo_root: Path) -> bool` — Report whether the repo is forge itself (its CLIs come from this tree).
- `regen_inputs(repo_root: Path, rel: str, blobs: dict[str, str] | None = None) -> str` — Fingerprint everything *rel* is built from, from the index.
- `input_predicate(repo_root: Path, rel: str) -> Callable[[str], bool]` — Return the test of whether a repo path is one of *rel*'s inputs.
- `forge_version() -> str` — Return the installed forge version, or ``""`` when unknowable.
- `regen_decisions(repo_root: Path, targets: list[tuple[str, str]]) -> tuple[list[RegenDecision], dict[str, dict[str, str]]]` — Decide each target doc and return the inputs needed to record a build.
- `record_regenerated(repo_root: Path, built: list[str], currents: dict[str, dict[str, str]]) -> None` — Record the docs just regenerated and re-staged, or verified in sync.

## `forge.release`

> _forge-release — cut an annotated ``vX.Y.Z`` release tag for tag-versioned repos._

- `_dirty_tree_error(repo_root: Path) -> str | None` _(internal)_ — Return an error when the working tree has uncommitted changes.
- `_wrong_branch_error(repo_root: Path, base_branch: str) -> str | None` _(internal)_ — Return an error when ``HEAD`` is not on *base_branch*.
- `_changelog_gate_error(repo_root: Path, tag: str) -> str | None` _(internal)_ — Return an error when ``CHANGELOG.md`` exists but lacks *tag*'s entry.
- `_detached_head_error(repo_root: Path, base_branch: str) -> str | None` _(internal)_ — Return an error unless ``HEAD`` is the tip of ``origin/<base_branch>``.
- `_declared_tag_or_error(repo_root: Path) -> tuple[str | None, str | None]` _(internal)_ — Resolve the tag ``--from-changelog`` should cut.
- `_stranded_entries_error(repo_root: Path, tag: str) -> str | None` _(internal)_ — Return an error when ``CHANGELOG.md`` changed since released *tag*.
- `_tag_exists(repo_root: Path, tag: str) -> bool` _(internal)_ — Return whether *tag* already exists locally or on ``origin``.
- `_select_branch_guard(repo_root: Path, base_branch: str, *, from_changelog_mode: bool) -> str | None` _(internal)_ — Choose the appropriate branch guard for the release mode.
- `_prepare_from_changelog(repo_root: Path) -> tuple[str | None, str | None]` _(internal)_ — Resolve and validate the tag declared in CHANGELOG.md.
- `_resolve_push_timeout(repo_root: Path, tag: str) -> int` _(internal)_ — Decide the outcome of a tag push that hit :data:`PUSH_TIMEOUT_S`.
- `_cut_release(repo_root: Path, tag: str, *, race_tolerant: bool = False) -> int` _(internal)_ — Create the annotated *tag* on ``HEAD`` and push it to ``origin``.
- `main() -> int` — Cut the ``vX.Y.Z`` release tag — bumped off the latest tag, or declared.

## `forge.resync`

> _forge-resync — regenerate managed artifacts and open a resync PR._

- `_forge_version() -> str` _(internal)_ — Return the installed forge-scripts version for branch naming.
- `_working_tree_dirty(root: Path) -> bool` _(internal)_ — Return ``True`` when the working tree has any pending change.
- `_open_resync_pr_url(root: Path) -> str | None` _(internal)_ — Return the URL of an already-open resync PR, or ``None``.
- `_run_bootstrap() -> int` _(internal)_ — Run ``install-forge-bootstrap`` in-process and return its exit code.
- `_provenance_evidence(root: Path) -> tuple[bool, str]` _(internal)_ — Run the provenance gates and format PR-body evidence.
- `_publish_resync(root: Path, version: str, base_branch: str) -> int` _(internal)_ — Branch, commit, push the regen diff and open the resync PR.
- `regenerate_artifact(root: Path, path: str, argv: tuple[str, ...]) -> bool` — Regenerate one artifact from the merged tree and byte-verify it.
- `main() -> int` — Run the resync loop; see the module docstring for the steps.

## `forge.run_context`

> _Detect the runtime context (interactive workstation vs. CI / automation)._

- `is_ci() -> bool` — Return True when a CI / automation marker env var is set.
- `is_non_interactive() -> bool` — Return True when running without a human at the terminal.
- `_stdin_is_tty() -> bool` _(internal)_ — Return ``sys.stdin.isatty()`` defensively (handles closed stdin).
- `git_auth_mode() -> AuthMode` — Detect the git / pip auth context the environment can actually use.
- `_ssh_agent_has_identity() -> bool` _(internal)_ — Return True when ``ssh-add -l`` reports at least one loaded key.
- `progress_logger(step_name: str, *, out: TextIO | None = None) -> Iterator[Callable[[str], None]]` — Yield a flushed printer; emit start / end markers with elapsed time.

## `forge.scratch_repo`

> _forge-scratch-repo — isolated scratch copies and scratch repos for agents._

- `class ScratchError` — A request this CLI refuses; the message says why.
- `_scratch_git(dest: Path, *args: str) -> str` _(internal)_ — Run git inside the scratch directory *dest* with the scratch flags.
- `_mark_scratch(dest: Path) -> None` _(internal)_ — Write the scratch marker into the scratch repo's local git config.
- `_work_tree_of(path: Path) -> Path | None` _(internal)_ — Return the top of the git work tree containing *path*, if any.
- `_check_parent(parent: Path) -> Path` _(internal)_ — Validate the directory the scratch copy will be created in.
- `_new_dest(parent: Path) -> Path` _(internal)_ — Create a fresh, empty scratch directory under *parent*.
- `_source_root() -> Path` _(internal)_ — Return the work tree the caller is in — the snapshot source.
- `_refuse_option_like(value: str, what: str) -> None` _(internal)_ — Refuse a ref or branch name git would read as an option.
- `_export_ref(source: Path, ref: str, dest: Path) -> None` _(internal)_ — Write the tree of *ref* in *source* into *dest*.
- `_copy_worktree(source: Path, dest: Path) -> None` _(internal)_ — Copy *source*'s tracked files, as they are on disk now, into *dest*.
- `_commit_all(dest: Path, message: str) -> None` _(internal)_ — Stage everything in *dest* (ignored paths too) and commit it.
- `snapshot(*, ref: str | None, worktree: bool, parent: Path) -> Path` — Create a one-commit scratch copy of the current checkout.
- `_spec_path(dest: Path, rel: str) -> Path` _(internal)_ — Resolve a spec file path inside *dest*, refusing any escape.
- `_load_spec(text: str) -> list[dict[str, Any]]` _(internal)_ — Parse and shape-check a build spec.
- `_switch_branch(dest: Path, commit: dict[str, Any], *, first: bool) -> None` _(internal)_ — Put *dest* on the branch a spec commit names, creating it if needed.
- `build(spec_text: str, *, parent: Path) -> Path` — Create a scratch repository from a JSON spec of commits.
- `_parser() -> argparse.ArgumentParser` _(internal)_ — Build the argument parser.
- `main(argv: list[str] | None = None) -> int` — Run the CLI.

## `forge.slow_tests_report`

> _forge-slow-tests-report — surface the slowest tests from a pytest run._

- `class Duration` — One test-phase timing parsed from a pytest durations section.
- `class CoverageScope` — Which source roots a coverage export is scoped to, and its repo root.
- `parse_durations(text: str) -> list[Duration]` — Extract and rank every durations entry in a pytest log.
- `format_report(durations: list[Duration], top: int) -> str` — Render a ranked durations table as plain text.
- `_baseline_key(duration: Duration) -> str` _(internal)_ — Return *duration*'s flat JSON key (``nodeid::phase``).
- `save_baseline(durations: list[Duration], path: Path) -> None` — Write *durations* as the committed baseline JSON at *path*.
- `load_baseline(path: Path) -> dict[str, float] | None` — Load the baseline mapping from *path*.
- `format_baseline_delta(durations: list[Duration], baseline: dict[str, float]) -> str` — Render the regression block comparing *durations* to *baseline*.
- `nodeid_base(nodeid: str) -> str` — Collapse a node id to the test function that owns it.
- `seconds_by_base(durations: list[Duration]) -> dict[str, float]` — Sum every phase and every parametrized variant per test function.
- `unique_statements(files: Iterable[tuple[str, object]], source_roots: list[str], *, repo_root: Path | None = None) -> tuple[dict[str, int], set[str]]` — Count statements covered by exactly one test function.
- `_worth_row(base: str, seconds: float, unique: int | None) -> tuple[tuple[int, float], str]` _(internal)_ — Render one ranking row and the key it sorts on.
- `format_coverage_ranking(durations: list[Duration], files: Iterable[tuple[str, object]], scope: CoverageScope, *, top: int, truncated: bool) -> str` — Rank test functions by unique covered statements per second.
- `durations_truncated(text: str) -> bool` — Return whether pytest actually hid durations entries in *text*.
- `_coverage_scope() -> tuple[list[str], Path | None]` _(internal)_ — Return the roots to scope counted statements to, and the repo they are in.
- `_default_log() -> Path` _(internal)_ — Return the pytest log read when ``--log`` is not given.
- `_read_source(log: str) -> str` _(internal)_ — Read the pytest log from a file path or stdin.
- `main() -> int` — Entry point for ``forge-slow-tests-report``.

## `forge.smart_test`

> _forge.smart_test — change-driven test selection by import depth._


## `forge.smart_test.cli`

> _forge-smart-test — change-driven test runner with depth tiers._

- `_smart_test_config(repo_root: Path) -> dict[str, object]` _(internal)_ — Return the ``[tool.forge.smart_test]`` table, or ``{}`` when absent.
- `_depth_from_commit(repo_root: Path, base_ref: str, cfg: dict[str, object]) -> str | None` _(internal)_ — Read a depth directive from the branch's commits, newest first.
- `_parse_depth(raw: str) -> int | str` _(internal)_ — Map a ``--depth`` token to an int tier or the ``full`` sentinel.
- `_with_run_log(repo_root: Path, header: str, run: Callable[[RunLog], tuple[int, str]]) -> int` _(internal)_ — Run *run* holding the log lock, with the log stamped up front.
- `_run_full(repo_root: Path, cfg: dict[str, object], changed: set[str], *, all_tests: bool = False, telemetry: bool = False) -> tuple[int, str]` _(internal)_ — Run the ``full`` tier with lifecycle deselection and metrics.
- `class _RunConfig` _(internal)_ — Configuration for a tiered test run.
- `_show(text: str) -> None` _(internal)_ — Write *text* to the console exactly as given.
- `_widening_notice(plan: SelectionPlan, depth: int, extra_depth0: set[str], changed: set[str]) -> str` _(internal)_ — Return a warning when this run selects nearly the whole suite.
- `_run_tiers(repo_root: Path, depth: int, plan: SelectionPlan, config: _RunConfig, log: RunLog) -> tuple[int, str]` _(internal)_ — Run depth batches 0..*depth* with fail-fast between them.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — Construct the ``forge-smart-test`` argument parser.
- `_read_ledger_tail(path: Path) -> tuple[str, bool]` _(internal)_ — Return the ledger's trailing text and whether it was truncated.
- `_cell(row: dict[str, str], key: str, *, width: int = _FIELD_MAX) -> str` _(internal)_ — Return *key*'s value as one printable, capped cell.
- `_num(row: dict[str, str], key: str) -> str` _(internal)_ — Return *key*'s value when it is a number, else ``?``.
- `_render_history(repo_root: Path) -> int` _(internal)_ — Print the recorded full-run history and return ``0``.
- `_render_lifecycle(repo_root: Path, cfg: dict[str, object]) -> int` _(internal)_ — Print development-marked files and their quiet time; return ``0``.
- `_escalate_to_full(repo_root: Path, base_ref: str, changed: set[str], cfg: dict[str, object]) -> bool` _(internal)_ — Return whether the change set must run the full suite.
- `_safe_fallback_mode(cfg: dict[str, object]) -> str` _(internal)_ — Resolve ``[tool.forge.smart_test].safe_fallback``.
- `_resolve_run_inputs(args: argparse.Namespace, repo_root: Path, cfg: dict[str, object]) -> tuple[str | int, str, set[str]]` _(internal)_ — Resolve what a run needs: its depth, the ref it diffs against, the changes.
- `_coverage_additions(args: argparse.Namespace, cfg: dict[str, object], changed: set[str]) -> tuple[set[str], bool]` _(internal)_ — Resolve coverage-validation settings and collect coverage additions.
- `main() -> int` — Select and run change-affected tests by depth; write the log.

## `forge.smart_test.coverage`

> _Coverage-validated test selection._

- `class ExportUnavailableError` — A coverage export cannot be used (missing, malformed, or too large).
- `_fmt_bytes(size: int) -> str` _(internal)_ — Render a byte count in human units, e.g. ``12.1 GB``.
- `available_memory_bytes() -> int | None` — Return the best-effort available memory in bytes, or ``None``.
- `class _StreamReader` _(internal)_ — Incrementally decode JSON values from a chunked text stream.
  - `peek(self) -> str` — Return the next significant character, or ``""`` at EOF.
  - `take(self) -> str` — Consume and return the next significant character.
  - `expect(self, char: str) -> None` — Consume *char*, raising ``ValueError`` on anything else.
  - `decode(self) -> object` — Decode one complete JSON value at the cursor.
- `_iter_files_entries(reader: _StreamReader) -> Iterator[tuple[str, object]]` _(internal)_ — Yield ``(filename, entry)`` pairs from a ``files`` object member.
- `_iter_top_level(reader: _StreamReader) -> Iterator[tuple[str, object]]` _(internal)_ — Yield ``(filename, entry)`` pairs from a coverage export's top level.
- `iter_export_files(coverage_json: Path, *, chunk_size: int = READ_CHUNK_SIZE) -> Iterator[tuple[str, object]]` — Stream ``(filename, file-info)`` entries from a coverage export.
- `_context_to_test(context: str) -> str | None` _(internal)_ — Reduce a coverage context to a repo-relative test file path.
- `_entry_tests(info: dict[str, object]) -> set[str]` _(internal)_ — Map one file entry's contexts to the test files covering it.
- `tests_covering(coverage_json: Path, changed_files: Iterable[str]) -> set[str]` — Return repo-relative test files whose coverage touches a changed file.

## `forge.smart_test.dependencies`

> _Reverse test→source import graph and depth expansion._

- `class SelectionPlan` — The tests smart-test would run, grouped by the depth they enter at.
  - `tests_up_to(self, depth: int) -> list[str]` — Return the sorted unique test relpaths selected at *depth* or below.
- `_roots(repo_root: Path) -> tuple[list[Path], list[Path]]` _(internal)_ — Return ``(source_dir_paths, test_dir_paths)`` as absolute paths.
- `_iter_py(roots: Iterable[Path]) -> Iterable[Path]` _(internal)_ — Yield every ``.py`` file under *roots*.
- `_is_test_file(path: Path) -> bool` _(internal)_ — Return whether pytest would collect *path* as a test module.
- `_unselectable_test(repo_root: Path) -> Callable[[str], bool]` _(internal)_ — Build the predicate for "this test file must not be selected".
- `all_test_files(repo_root: Path, unselectable: Callable[[str], bool] | None = None) -> set[str]` — Return every repo-relative test file under the configured test roots.
- `_dotted(node: ast.expr) -> str | None` _(internal)_ — Return the dotted name of an attribute/name chain, or ``None``.
- `_string_literals(args: list[ast.expr]) -> list[str]` _(internal)_ — Return the string-constant values among *args*, in order.
- `_classify_patch_call(node: ast.Call) -> str | None` _(internal)_ — Classify a call node as a patch variant: ``"patch"``, ``"dict"``, or ``None``.
- `_collect_sys_modules_targets(node: ast.Call, targets: set[str]) -> None` _(internal)_ — Extract module names from a ``patch.dict("sys.modules", {…})`` call.
- `_patch_targets(tree: ast.Module) -> set[str]` _(internal)_ — Return the dotted module-attribute targets of ``mock.patch`` calls.
- `_arg_names(args: ast.arguments) -> set[str]` _(internal)_ — Return every parameter name of *args* — fixtures inject by name.
- `_call_fixture_ref(node: ast.Call) -> tuple[str | None, bool]` _(internal)_ — Classify one call node for fixture-name references.
- `_fixture_refs(tree: ast.Module) -> tuple[set[str], bool]` _(internal)_ — Return the fixture names *tree* references, plus its generate-tests flag.
- `class _Graph` _(internal)_ — The internal import graph plus the name↔path mapping.
- `_parse_sources(repo_root: Path, source_roots: list[Path], test_roots: list[Path], *, follow_mock_patches: bool = False) -> tuple[dict[str, tuple[str, set[str]]], set[str], dict[str, set[str]], set[str]]` _(internal)_ — Parse all source and test files into an import target map.
- `build_graph(repo_root: Path, *, follow_mock_patches: bool = False, include_ancestor_edges: bool = False) -> _Graph` — Parse the repo into an internal import graph.
- `unscanned_conftests(repo_root: Path, changed: set[str]) -> set[str]` — Return changed ``conftest.py`` files outside every test root.
- `_conftest_edges(graph: _Graph) -> dict[str, set[str]]` _(internal)_ — Map each test module to the conftests pytest loads for it.
- `_is_fixture_decorator(dec: ast.expr) -> bool` _(internal)_ — Return whether *dec* is a ``pytest.fixture`` decorator, called or not.
- `_fixture_is_autouse(dec: ast.expr) -> bool` _(internal)_ — Return whether a fixture decorator call sets ``autouse=True``.
- `_changed_lines(old_src: str, new_src: str) -> tuple[set[int], set[int]]` _(internal)_ — Return the 1-based line numbers that differ between two sources.
- `_classify_conftest_change(repo_root: Path, base_ref: str, rel: str) -> set[str] | None` _(internal)_ — Classify what changed inside one conftest: narrow fixture names, or ``None``.
- `_fold_conftest_side(tree: ast.Module, changed: set[int], names: set[str]) -> bool` _(internal)_ — Fold one version's changed top-level nodes into *names*.
- `_conftest_fixture_changes(repo_root: Path, base_ref: str, changed: set[str], graph: _Graph) -> dict[str, set[str] | None]` _(internal)_ — Map each changed in-graph conftest module to its narrow fixture names.
- `_narrow_conftest_edges(repo_root: Path, base_ref: str, changed_files: set[str], graph: _Graph, importers: dict[str, set[str]]) -> None` _(internal)_ — Restrict changed conftests' reverse edges to fixture-referencing tests.
- `select_tests(repo_root: Path, changed_files: set[str], max_depth: int, *, follow_mock_patches: bool = False, base_ref: str | None = None) -> SelectionPlan` — Compute the depth-layered test selection for a change set.
- `render_plan(plan: SelectionPlan, depth: int) -> str` — Render a parseable ``--show-files`` plan for *depth*.

## `forge.smart_test.git_helpers`

> _Git plumbing for smart-test change detection._

- `visible_paths(repo_root: Path) -> set[str] | None` — Return the repo-relative paths git can see, or None when unknown.
- `_ref_exists(repo_root: Path, ref: str) -> bool` _(internal)_ — Return whether *ref* resolves to a commit in the repo.
- `resolve_base_ref(repo_root: Path, override: str | None = None) -> str` — Resolve the ref to diff ``HEAD`` against for change detection.
- `effective_base_ref(repo_root: Path, base_ref: str, *, explicit: bool) -> tuple[str | None, str]` — Return the ref to diff against once ``HEAD`` itself is accounted for.
- `head_commit_message(repo_root: Path) -> str` — Return ``HEAD``'s full commit message (subject + body).
- `commit_messages_in_range(repo_root: Path, base_ref: str) -> list[str]` — Return the commit messages in ``base_ref..HEAD``, newest first.
- `_changed_files_all_sources(repo_root: Path, base_ref: str) -> set[str]` _(internal)_ — Union every changed path across the four change sources.
- `changed_python_files(repo_root: Path, base_ref: str) -> set[str]` — Return repo-relative ``.py`` files changed vs *base_ref*.
- `changed_non_python_files(repo_root: Path, base_ref: str, *, ignore_globs: tuple[str, ...] = ()) -> set[str]` — Return changed non-``.py`` files the selector cannot map to tests.

## `forge.smart_test.lifecycle`

> _Test-lifecycle mechanics for forge-smart-test (FOUNDATION §8)._

- `class RunMetrics` — Per-run metrics appended to the smart-test history ledger.
- `skip_days_from(cfg: dict[str, object]) -> float` — Return the quiet window from *cfg*, or the default.
- `development_marked_files(repo_root: Path, test_files: set[str]) -> set[str]` — Return the subset of *test_files* classified as development tests.
- `_has_development_pytestmark(text: str) -> bool` _(internal)_ — Return whether *text* carries a top-level development pytestmark.
- `days_since_last_touch(repo_root: Path, rel_path: str) -> float` — Return days since *rel_path*'s last commit.
- `lifecycle_skippable(repo_root: Path, test_files: set[str], changed: set[str], *, skip_days: float = DEFAULT_SKIP_DAYS) -> set[str]` — Return development files an ordinary full run may deselect.
- `failed_files(pytest_output: str) -> set[str]` — Extract failing test-file paths from pytest output.
- `append_history(repo_root: Path, metrics: RunMetrics) -> None` — Append one record-only metrics line for a full run.

## `forge.smart_test.run_log`

> _Single-writer lock and incremental log sink for ``forge-smart-test``._

- `class LockHeldError` — Another live ``forge-smart-test`` run holds the log lock.
- `_pid_alive(pid: int) -> bool` _(internal)_ — Return whether a process with *pid* exists.
- `_read_holder(lock: Path) -> tuple[int, str]` _(internal)_ — Read the ``<pid> <started>`` line a lock file holds.
- `_take_over_stale(lock: Path, dead_pid: int) -> None` _(internal)_ — Move a stale lock out of the way without clobbering a live one.
- `_create_lock(lock: Path, line: str) -> bool` _(internal)_ — Create *lock* already holding *line*, failing if it exists.
- `_holder_live(lock: Path, pid: int) -> bool` _(internal)_ — Return whether the lock's recorded holder must be respected.
- `acquire_lock(repo_root: Path) -> Path` — Take the log-directory lock for this process.
- `release_lock(lock: Path) -> None` — Remove the lock if this process still holds it.
- `_write_sink(path: Path, text: str, *, append: bool) -> None` _(internal)_ — Write *text* to *path* without following a symlink there.
- `class RunLog` — The two log sinks of one run, written incrementally.
  - `for_repo(cls, repo_root: Path, names: tuple[str, ...]) -> RunLog` — Build the sinks for *repo_root*'s log directory.
  - `start(self, repo_root: Path, header: str = '') -> None` — Truncate the sinks and write the start-of-run stamp and header.
  - `append(self, text: str) -> None` — Append *text* to every sink.
  - `complete(self, verdict: str) -> None` — Write the completion line that marks the log whole.

## `forge.smart_test.runner`

> _Pytest execution for smart-test._

- `clear_python_cache(repo_root: Path) -> None` — Delete every ``__pycache__`` directory under *repo_root*.
- `_coverage_available() -> bool` _(internal)_ — Return whether the ``pytest-cov`` plugin is importable.
- `run_pytest(repo_root: Path, test_paths: Sequence[str], *, coverage: bool = False, telemetry_label: str | None = None, on_output: Callable[[str], None] | None = None) -> tuple[int, str]` — Run ``pytest`` once over *test_paths* and return ``(exit_code, output)``.
- `_run_streamed(cmd: list[str], repo_root: Path, notice: str, on_output: Callable[[str], None]) -> tuple[int, str]` _(internal)_ — Run *cmd*, passing each output line on as it arrives.
- `_finalize(code: int, output: str, *, selected: bool) -> tuple[int, str]` _(internal)_ — Apply the "no tests collected" rule to a finished pytest run.

## `forge.telemetry`

> _forge-telemetry — resource-profiling wrapper for test/command runs._

- `validated_label(label: str) -> str` — Return *label* unchanged after validating it as an artifact suffix.
- `telemetry_available() -> bool` — Return whether sampling can run at all (``psutil`` importable).
- `class Sample` — One point of the resource profile.
- `_telemetry_config(root: Path) -> tuple[float, bool]` _(internal)_ — Read ``[tool.forge.telemetry]``, degrading misshaped values to defaults.
- `_tree_rss_bytes(proc: Process) -> int` _(internal)_ — Return the summed RSS of *proc* and every live descendant.
- `_sample(proc: Process, started: float) -> Sample` _(internal)_ — Take one sample of the child's tree RSS and host CPU.
- `_format_log(cmd: Sequence[str], samples: list[Sample], exit_code: int, elapsed: float) -> str` _(internal)_ — Render the plain-text telemetry report.
- `class _Summary` _(internal)_ — Aggregates of one run's samples.
- `class _RunHistory` _(internal)_ — Information to append to the telemetry history log.
- `_summarize(samples: list[Sample]) -> _Summary | None` _(internal)_ — Return the run's aggregate summary, or ``None`` for empty samples.
- `_append_history(root: Path, history: _RunHistory, label: str) -> None` _(internal)_ — Append one summary line for this run to ``telemetry_history.log``.
- `_render_history(root: Path) -> int` _(internal)_ — Print the run-history trend table for ``forge-telemetry --history``.
- `_render_plot(root: Path, samples: list[Sample], label: str = '') -> None` _(internal)_ — Write ``code_health/telemetry[_<label>].png``, or log why it was skipped.
- `run_command(cmd: Sequence[str], root: Path, *, capture: bool = False, cwd: Path | None = None, label: str = '') -> tuple[int, str]` — Run *cmd* under resource sampling and write the telemetry artifacts.
- `main(argv: list[str] | None = None) -> int` — Run the telemetry CLI: ``forge-telemetry -- <cmd> ...``.

## `forge.text_budget`

> _The one length convention for text an agent writes._

- `refusal_threshold(ceiling: int, *, refuse_over: int | None = None) -> int` — Return the word count past which text of this kind is refused.
- `length_verdict(words: int, ceiling: int, *, refuse_over: int | None = None) -> Literal['ok', 'warn', 'refuse']` — Return which band *words* falls in for its *ceiling*.

## `forge.text_clip`

> _Shared "keep N characters, then add a marker" text cut._

- `truncate(text: str, limit: int, *, suffix: str = '…') -> str` — Return *text* cut to *limit* characters plus *suffix* when longer.

## `forge.update_branch`

> _forge-update-branch — bring a feature branch up to date with its base._

- `class UpdateRefusedError` — A guard refused; the message names the remedy possible in this state.
- `class Resolution` — What one resolve pass did, and what it left.
  - `automatic(self) -> list[str]` — Every path this pass resolved, in report order.
- `_stage_blobs(root: Path, path: str) -> dict[int, str]` _(internal)_ — Return the index stage blobs of an unmerged *path* (1 base, 2 ours, 3 theirs).
- `_branch_blobs(root: Path, path: str) -> set[str]` _(internal)_ — Return the versions of *path* this branch wrote and the base never had.
- `_take_ours(root: Path, path: str) -> None` _(internal)_ — Resolve *path* to the branch side and stage it.
- `_staged_with_markers(root: Path, paths: set[str]) -> list[str]` _(internal)_ — Return which of *paths* are staged with conflict markers still in them.
- `_added_by_one_side(blobs: dict[int, str]) -> bool` _(internal)_ — Return whether only one side added the path, with no common ancestor.
- `_is_df_artifact(root: Path, path: str) -> bool` _(internal)_ — Return whether *path* is the name git invents for a file/dir clash.
- `_take_added_side(root: Path, path: str, blobs: dict[int, str]) -> None` _(internal)_ — Stage the one side that added *path*.
- `_has_markers(path: Path) -> bool` _(internal)_ — Return whether *path* still holds a git conflict marker line.
- `stage_hand_resolved(root: Path) -> list[str]` — Stage conflicted files whose markers are gone, so a resolver only edits.
- `resolve(root: Path) -> Resolution` — Resolve every conflicted path whose answer is mechanical, and stage it.
- `_base_ref(root: Path, base: str | None) -> tuple[str, str]` _(internal)_ — Return the base branch name and its remote-tracking ref.
- `_dirty(root: Path) -> bool` _(internal)_ — Return whether the tree has any change, untracked files included.
- `_record_stop(root: Path, base_ref: str, done: Resolution) -> Path | None` _(internal)_ — Write an intake lesson for a stop, so the escape's use is measured.
- `_listed(paths: list[str]) -> str` _(internal)_ — Return *paths* comma-joined, capped for a commit message.
- `_message(base_ref: str, branch: str, done: Resolution) -> str` _(internal)_ — Return the merge commit message, naming every automatic resolution.
- `_blob(root: Path, rev: str, path: str) -> str | None` _(internal)_ — Return the blob *path* holds at *rev*, or ``None`` when absent.
- `_conflicted_and_automerge(root: Path) -> tuple[set[str], str]` _(internal)_ — Return the paths the merge conflicts on and git's automatic merge tree.
- `_check_resolution(root: Path, done: Resolution) -> list[str]` _(internal)_ — Check the staged result and return the paths edited by hand.
- `_commit(root: Path, message: str, *, gated: bool) -> None` _(internal)_ — Commit the merge, with or without the pre-commit gate.
- `_open_pr_number(root: Path, branch: str) -> int | None` _(internal)_ — Return the open PR whose head branch is *branch*, or ``None``.
- `_report_wrapup_staleness(root: Path, branch: str) -> None` _(internal)_ — Log when the branch's open PR has a posted wrap-up that no longer names its head.
- `_finish(root: Path, base_ref: str, done: Resolution) -> int` _(internal)_ — Check and commit a fully resolved merge.
- `_stop(root: Path, base_ref: str, done: Resolution) -> int` _(internal)_ — Report the conflicts that need judgment and leave the merge in progress.
- `_fast_forwardable(root: Path, base_ref: str) -> bool` _(internal)_ — Return whether the sync is a fast-forward rather than a merge.
- `_fast_forward(root: Path, branch: str, base_ref: str) -> int` _(internal)_ — Advance *branch* to *base_ref* without a merge commit, and report it.
- `start(root: Path, base: str | None) -> int` — Merge the base into the current branch and resolve what is mechanical.
- `resume(root: Path, base: str | None) -> int` — Finish a merge in progress once its judgment conflicts are resolved.
- `_build_parser() -> argparse.ArgumentParser` _(internal)_ — The CLI surface.
- `main(argv: list[str] | None = None) -> int` — Entry point for ``forge-update-branch``.

## `forge.upgrade`

> _forge-upgrade — one-command consumer upgrade flow._

- `_ref_type(value: str) -> str` _(internal)_ — Argparse type validator for ``--to``.
- `class Pin` — A forge-scripts pin parsed from a consumer's pin-carrying file.
- `_pin_regex_for(path: Path) -> re.Pattern[str]` _(internal)_ — Return the pin regex matching *path*'s syntax.
- `_pin_candidate_files(repo_root: Path) -> list[Path]` _(internal)_ — Return pin-carrying candidate files in search-priority order.
- `pinned_ref(pyproject_text: str) -> str | None` — The forge-scripts ref a ``pyproject.toml``'s text pins, if any.
- `find_pin(repo_root: Path) -> Pin | None` — Locate the ``forge-scripts`` pin in *repo_root*'s dependency files.
- `_rewrite_pin(pin: Pin, new_ref: str) -> str` _(internal)_ — Return the file content with *pin*'s line rewritten to *new_ref*.
- `git_url_for(auth_mode: AuthMode, ref: str) -> str` — Return the ``git+...`` URL pip should resolve for *ref* under *auth_mode*.
- `uses_pixi_lock(repo_root: Path) -> bool` — Return whether *repo_root* installs its environment from a pixi lock.
- `install_command(repo_root: Path, ref: str, *, auth_mode: AuthMode = 'https-anonymous') -> str` — Return the command that installs *ref* the way this repo installs.
- `pip_command(ref: str, *, auth_mode: AuthMode = 'https-anonymous') -> str` — Return the exact ``pip install`` line for a given pin ref.
- `_resolve_target_ref_or_none(args: argparse.Namespace, current_ref: str | None) -> str | None` _(internal)_ — Resolve the target ref from CLI flags, falling back to current.
- `_resolve_target_ref(args: argparse.Namespace, current_ref: str | None) -> str` _(internal)_ — Resolve the target ref or exit when undetermined.
- `_write_atomic(path: Path, content: str) -> None` _(internal)_ — Replace *path*'s contents with *content*, atomically.
- `_run_phase1(args: argparse.Namespace, root: Path) -> tuple[int, str | None]` _(internal)_ — Phase 1 — detect the pin, rewrite it, print the install command.
- `_read_changelog() -> str | None` _(internal)_ — Return forge's packaged ``CHANGELOG.md`` text, or ``None`` if unavailable.
- `_changelog_sections(changelog_text: str) -> list[tuple[str, str]]` _(internal)_ — Split the changelog into ``(version, section body)`` pairs, newest first.
- `_consumer_upgrade_notes(changelog_text: str, *, max_versions: int = 3) -> str | None` _(internal)_ — Extract the most recent ``⚠️ Upgrade notes`` lanes from the changelog.
- `_majors_missing_upgrade_notes(changelog_text: str, *, max_versions: int = 3) -> list[str]` _(internal)_ — Return recent major releases that document no upgrade-notes lane.
- `_recent_action_items(changelog_text: str, *, max_versions: int = _ACTIONS_MAX_VERSIONS) -> list[tuple[str, str]]` _(internal)_ — Return ``**Action:**`` items from the newest marker-bearing versions.
- `_installed_revision() -> str | None` _(internal)_ — Return the installed forge-scripts build's requested git revision.
- `pin_revision_mismatch(root: Path) -> tuple[str, str] | None` — Return ``(pinned_ref, installed_ref)`` on a provable pin/install mismatch.
- `_upstream_v_tags() -> list[str] | None` _(internal)_ — Best-effort list of forge's upstream release tags.
- `_unassembled_notes_warning(target_ref: str, changelog_text: str | None, *, upstream_tags: list[str] | None = None) -> str | None` _(internal)_ — Return a warning when *target_ref*'s own notes are not written yet.
- `_print_upgrade_notes() -> None` _(internal)_ — Surface consumer-action upgrade notes after a successful upgrade.
- `_run_phase2(root: Path) -> int` _(internal)_ — Phase 2 — verify the install matches the pin, then re-sync artifacts.
- `_run_pip_install(ref: str, *, auth_mode: AuthMode, timeout_seconds: int | None) -> int` _(internal)_ — Run the force-reinstall pip command, wrapped in a progress logger.
- `_finish_apply(target_ref: str, root: Path) -> int` _(internal)_ — Verify the installed build, then re-sync artifacts after a successful pip.
- `_run_apply(args: argparse.Namespace, root: Path) -> int` _(internal)_ — ``--apply``: do phase 1 + run pip + do phase 2, in one command.
- `main() -> int` — One-command forge upgrade entry point.

## `forge.verify_agent_doc`

> _verify-forge-agent-doc — keep a hand-maintained agent-architecture doc in line._

- `_config_doc_path(root: Path) -> str | None` _(internal)_ — Return the configured agent-doc path, or ``None`` to self-skip.
- `_plugin_roster() -> dict[str, set[str]]` _(internal)_ — Select the plugin skill and hook names this checker enriches with.
- `_extra_roster(root: Path) -> dict[str, set[str]]` _(internal)_ — Read the consumer escape-hatch roster additions from config.
- `_roster(root: Path) -> dict[str, set[str]]` _(internal)_ — Discover the repo's agents, skills, hooks, and CLIs.
- `_is_generated_copy(name: str) -> bool` _(internal)_ — Say whether *name* is forge's generated copy of a definition.
- `_published_fleet_names(roster: dict[str, set[str]]) -> frozenset[str]` _(internal)_ — Return every agent and skill name under its published spelling.
- `_check_doc(doc: str, roster: dict[str, set[str]]) -> list[str]` _(internal)_ — Return coverage + dangling problems for *doc* against *roster*.
- `class Edge` — One hand-curated mermaid edge (``src --[verb]--> dst``) in the agent doc.
- `_parse_blocks(doc: str) -> list[tuple[list[Edge], dict[str, set[str]]]]` _(internal)_ — Parse each mermaid block into its edges and node-class declarations.
- `_node_kind_ids(roster: dict[str, set[str]]) -> dict[str, set[str]]` _(internal)_ — Map each node kind to the mermaid ids its roster names produce.
- `_discover_invokes(root: Path) -> set[tuple[str, str]]` _(internal)_ — Collect the skill→agent delegations wired in the repo's skill files.
- `_guard_map(root: Path) -> dict[str, list[str]]` _(internal)_ — Read the configured agent→hooks guard map, degrading to empty on misshape.
- `_check_endpoints(blocks: list[tuple[list[Edge], dict[str, set[str]]]], kind_ids: dict[str, set[str]]) -> list[str]` _(internal)_ — Return problems for edge endpoints that resolve to no real node.
- `_check_invokes(invokes: set[tuple[str, str]], roster: dict[str, set[str]], edge_pairs: set[tuple[str, str]]) -> list[str]` _(internal)_ — Return problems for wired skill→agent delegations missing from the doc.
- `_check_guard_map(guard_map: dict[str, list[str]], roster: dict[str, set[str]], edge_pairs: set[tuple[str, str]]) -> list[str]` _(internal)_ — Return problems for configured agent→hook guards missing from the doc.
- `_check_edges(root: Path, doc: str, roster: dict[str, set[str]]) -> list[str]` _(internal)_ — Run the three structural edge checks against *doc*.
- `_classify_mention(text: str) -> str | None` _(internal)_ — Describe the highest-priority graph-relevant mention in *text*, or ``None``.
- `_run_git_diff(root: Path, base: str, paths: list[str]) -> str | None` _(internal)_ — Execute git diff and return its output, or None on error.
- `_update_file_context(line: str, a_file: str, b_file: str) -> tuple[str, str] | None` _(internal)_ — Process a diff header line and return updated file context.
- `_process_content_line(line: str, a_file: str, b_file: str) -> str | None` _(internal)_ — Classify a diff content line and return a report entry if graph-relevant.
- `_diff_report(root: Path, base: str) -> list[str]` _(internal)_ — Classify the graph-relevant mentions a PR added or removed vs *base*.
- `_handle_diff_mode(root: Path, path: str, base: str) -> None` _(internal)_ — Report graph-relevant changes in diff mode.
- `_handle_normal_mode(root: Path, doc: str, roster: dict[str, set[str]], path: str) -> int` _(internal)_ — Check coverage, dangling references, and edge structure in normal mode.
- `main(argv: list[str] | None = None) -> int` — Run the agent-doc verifier.

## `forge.verify_cli_wiring`

> _verify-forge-cli-wiring — assert every project script has a real caller._

- `_entry_module_path(entry_point: str) -> str` _(internal)_ — Translate a ``[project.scripts]`` entry point to its source path.
- `_expand_source(root: Path, source: str) -> list[Path]` _(internal)_ — Expand a :data:`WIRING_SOURCES` entry into concrete files.
- `_build_wiring_index(root: Path) -> list[tuple[Path, str]]` _(internal)_ — Read every wiring source once. Returns ``(path, text)`` pairs.
- `_reachable(name: str, self_path: Path, index: list[tuple[Path, str]]) -> list[Path]` _(internal)_ — Return wiring files where *name* appears, excluding *self_path*.
- `_read_exempt(root: Path) -> dict[str, str]` _(internal)_ — Load the optional ``cli_wiring_exempt.toml`` exempt list.
- `_classify_scripts(root: Path, scripts: dict[str, str], exempt: dict[str, str], index: list[tuple[Path, str]]) -> tuple[list[str], list[str]]` _(internal)_ — Classify each script as reachable, exempt, or unreachable.
- `_emit_report(unreachable: list[str], stale_exempt: list[str]) -> None` _(internal)_ — Log findings: unreachable scripts and stale exempt entries.
- `_check_wiring(root: Path) -> int` _(internal)_ — Run the reachability check and report findings.
- `main() -> int` — Entry point for ``verify-forge-cli-wiring``.

## `forge.verify_cve_usage`

> _verify-forge-cve-usage — second-stage CVE filter on top of pip-audit._

- `class Finding` — One matched vulnerable-usage occurrence.
- `class Coverage` — Which reported advisories the pattern map let the scan check.
- `load_patterns(root: Path) -> dict[str, dict[str, object]] | None` — Load the consumer's ``cve_usage_patterns.toml`` map.
- `_load_audit_data(root: Path, audit_json: Path | None) -> dict | None` _(internal)_ — Return pip-audit's parsed report, from the sidecar or a live run.
- `active_cve_ids(root: Path, audit_json: Path | None = None) -> set[str] | None` — Return the advisory / CVE IDs pip-audit currently reports.
- `_usable_patterns(entry: dict[str, object]) -> list[re.Pattern[str]]` _(internal)_ — Return an entry's patterns that can actually be searched for, compiled.
- `coverage(patterns: dict[str, dict[str, object]], advisories: list[pip_audit_json.Advisory]) -> Coverage` — Split the reported advisories into the ones the map can check and the rest.
- `_iter_source_lines(root: Path) -> Iterable[tuple[str, int, str]]` _(internal)_ — Yield ``(repo_relative_path, line_no, text)`` for every source line.
- `scan(root: Path, patterns: dict[str, dict[str, object]], active: set[str]) -> list[Finding]` — Grep the source for the patterns of every active, mapped CVE.
- `_advisory_label(advisory: pip_audit_json.Advisory) -> str` _(internal)_ — Name an advisory for the report: its primary ID, else its first alias.
- `_render(findings: list[Finding], cov: Coverage) -> str` _(internal)_ — Render the ``code_health/cve_usage.log`` body.
- `inactive_cves(patterns: dict[str, dict[str, object]], active: set[str]) -> list[tuple[str, str]]` — Return mapped CVE IDs that pip-audit is *not* currently reporting.
- `_render_inactive(dormant: list[tuple[str, str]]) -> str` _(internal)_ — Render the ``--list-inactive`` report body.
- `_run_list_inactive(root: Path, audit_json: Path | None) -> int` _(internal)_ — Print dormant mapped CVEs; never mutates the map. Always exits 0.
- `_run_check(root: Path, audit_json: Path | None) -> int` _(internal)_ — Run the usage check and log its report; the body of :func:`main`.
- `main() -> int` — CLI entry point.

## `forge.verify_doc_consistency`

> _verify-forge-doc-consistency — check machine-checkable doc claims vs repo state._

- `_check_cli_coverage(repo_root: Path) -> list[str]` _(internal)_ — Return findings for ``[project.scripts]`` names missing from the CLI reference.
- `_provenance_prose_tokens(text: str) -> set[str]` _(internal)_ — Collect ``*_check`` tokens from *text*'s provenance-adjacent lines.
- `_check_provenance_gate_names(repo_root: Path) -> list[str]` _(internal)_ — Return findings for provenance gate-step names drifting from the constant.
- `main() -> int` — CLI entry point.

## `forge.verify_docstring_coverage`

> _verify-forge-docstring-coverage — measure docstring coverage % across the repo._

- `_interrogate_config(data: dict) -> tuple[InterrogateConfig, float, list[str]]` _(internal)_ — Build the interrogate config + threshold + excludes from TOML data.
- `_badge_enabled(data: dict) -> bool` _(internal)_ — Return True when the consumer opted into badge generation.
- `_write_badge(repo_root: Path, results: object) -> Path` _(internal)_ — Write a coverage SVG badge under ``.badges/`` and return its path.
- `_emit_missing_list(results: object) -> None` _(internal)_ — Print a parseable ``MISSING:`` section listing every undocumented symbol.
- `_scan_paths(repo_root: Path) -> list[str]` _(internal)_ — Resolve the docstring-coverage scan roots via the shared resolver.
- `main() -> int` — CLI entry point for ``verify-forge-docstring-coverage``.

## `forge.verify_docstrings`

> _verify-forge-docstrings — verify docstring accuracy against code signatures._

- `class Issue` — Represents a docstring issue found during verification.
- `_has_section(docstring: str, *names: str) -> bool` _(internal)_ — Return whether *docstring* has a section header named one of *names*.
- `class DocstringVerifier` — AST visitor to verify docstrings match function signatures.
  - `visit_Module(self, node: ast.Module) -> None` — Check module-level docstring.
  - `visit_ClassDef(self, node: ast.ClassDef) -> None` — Check class docstring.
  - `visit_FunctionDef(self, node: ast.FunctionDef) -> None` — Check function/method docstring.
  - `visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None` — Check async function/method docstring.
- `verify_file(filepath: Path) -> list[Issue]` — Verify docstrings in a single file.
- `_group_issues_by_severity(all_issues: list[Issue]) -> tuple[list[Issue], list[Issue], list[Issue]]` _(internal)_ — Split issues into errors, warnings, and info lists.
- `_short_path(full: str, repo_root_str: str) -> str` _(internal)_ — Return *full* relative to repo root (best-effort).
- `_log_at_level(level: int, label: str, issues: list[Issue], repo_root_str: str) -> None` _(internal)_ — Log issues at a given severity level, one per line.
- `_log_warnings_grouped(warnings: list[Issue], repo_root_str: str) -> None` _(internal)_ — Log warnings grouped by file.
- `_log_issues(errors: list[Issue], warnings: list[Issue], infos: list[Issue], repo_root: Path, *, file_count: int) -> None` _(internal)_ — Log categorized issues and print a summary line.
- `main() -> int` — Main entry point for docstring verification.

## `forge.verify_repo_structure`

> _verify-forge-repo-structure — verify REPO_STRUCTURE.md matches the actual tree._

- `class Folder` — A folder declared by a heading or numbered item.
- `class Bullet` — A ``- <name>:`` bullet naming one file or folder.
- `class NamedPath` — A backticked path inside a description or paragraph.
- `class RepoMap` — Everything the checks need from a parsed ``REPO_STRUCTURE.md``.
- `class Listing` — The repository's files as git sees them.
  - `from_files(cls, files: set[str] | list[str]) -> Listing` — Build a listing, deriving the folder set from the file paths.
  - `exists(self, path: str) -> bool` — Check whether a repo-relative path is a known file or folder.
  - `children(self, folder: str) -> set[str]` — Return a folder's direct children that a full listing must name.
- `class Findings` — Result of checking a map against the repository.
  - `in_sync(self) -> bool` — Whether every rule passed.
- `should_ignore(name: str) -> bool` — Check whether a path segment matches an ignore pattern.
- `_is_exempt(name: str) -> bool` _(internal)_ — Whether a direct child is exempt from full listings.
- `_parent_dirs(path: str) -> list[str]` _(internal)_ — Return every folder enclosing a repo-relative file path.
- `_under_ignored_root(path: str) -> bool` _(internal)_ — Whether a repo-relative path lies under an ignored root.
- `_normalize(path: str) -> str` _(internal)_ — Normalise a doc-supplied path to repo-relative form without slashes.
- `class _MapParser` _(internal)_ — Line-by-line state machine turning map markdown into a ``RepoMap``.
  - `folder(self) -> str | None` — The folder the current line is described under, if any.
  - `feed(self, lineno: int, line: str) -> None` — Consume one markdown line.
  - `result(self) -> RepoMap` — Return the parsed map.
- `_looks_like_path(token: str) -> bool` _(internal)_ — Whether a backticked token names a concrete repository path.
- `parse_map(content: str) -> RepoMap` — Parse ``REPO_STRUCTURE.md`` text.
- `git_listing(root: Path) -> Listing` — List the repository's tracked and untracked-unignored files.
- `_checkable(root: Path, path: str) -> bool` _(internal)_ — Whether a doc-supplied path is inside the repo and not ignored.
- `find_missing(repo_map: RepoMap, listing: Listing, root: Path) -> list[str]` — Find listed files and declared folders absent from the repository.
- `strict_folders(repo_map: RepoMap, listing: Listing, root: Path) -> list[str]` — Return the folders whose full listing is enforced.
- `find_unlisted(repo_map: RepoMap, listing: Listing, folders: list[str]) -> list[str]` — Find entries of fully-listed folders that the map does not name.
- `find_stale_names(repo_map: RepoMap, listing: Listing) -> list[str]` — Find backticked description paths that resolve nowhere.
- `find_violations(repo_map: RepoMap, root: Path) -> list[str]` — Find opening, prose and containment violations.
- `path_is_covered(path: str, documented_paths: set[str]) -> bool` — Check whether a path is covered by the documented paths.
- `check_map(repo_map: RepoMap, listing: Listing, root: Path) -> Findings` — Run every rule against a parsed map.
- `verify_structure(root: Path, *, verbose: bool = False) -> Findings` — Verify REPO_STRUCTURE.md against the repository.
- `_log_parsed(repo_map: RepoMap) -> None` _(internal)_ — Log every folder and bullet the parser read.
- `_log_group(title: str, marker: str, items: tuple[str, ...]) -> None` _(internal)_ — Log one finding group when it is non-empty.
- `_log_summary(findings: Findings) -> None` _(internal)_ — Log every count, on a pass as well as on drift.
- `_log_fix_instructions(findings: Findings) -> None` _(internal)_ — Log instructions for resolving the detected drift.
- `main() -> int` — Verify REPO_STRUCTURE.md is in sync with the repository tree.

## `forge.verify_test_naming`

> _verify-forge-test-naming — verify test naming standards compliance._

- `is_helper_module(filepath: Path) -> bool` — Return whether *filepath* is a shared test-helper module, not a test file.
- `class Issue` — Represents a test naming issue found during verification.
- `class TestNamingVerifier` — AST visitor to verify test naming standards.
  - `visit_FunctionDef(self, node: ast.FunctionDef) -> None` — Check function definition for naming issues.
  - `visit_ClassDef(self, node: ast.ClassDef) -> None` — Visit class definition and track class context.
  - `visit_Assign(self, node: ast.Assign) -> None` — Check module-level variable assignments for naming conventions.
- `verify_file(filepath: Path) -> list[Issue]` — Verify test naming standards in a single file.
- `_check_file_name_alignment(filepath: Path) -> list[Issue]` _(internal)_ — Verify the ``test_`` prefix on test file names (Rule 2).
- `_check_duplicate_file_names(all_files: list[Path]) -> list[Issue]` _(internal)_ — Check for duplicate or ambiguous file names.
- `_resolve_test_files(repo_root: Path, target: str | None, scope: str) -> list[str]` _(internal)_ — Return repo-relative test file paths from CLI arg, scope, or git diff.
- `_scan_files(py_files: list[str], repo_root: Path) -> tuple[list[Issue], list[str], int]` _(internal)_ — Verify each file, plus a cross-file duplicate-name check.
- `_log_warnings(warnings: list[Issue]) -> None` _(internal)_ — Print warnings grouped by file.
- `_report(files_scanned: int, all_issues: list[Issue], files_with_issues: list[str]) -> None` _(internal)_ — Print the verification summary.
- `main() -> int` — Main entry point for test naming verification.

## `forge.verify_workflow_injection`

> _verify-forge-workflow-injection — fail on attacker-controlled ``run:`` interpolation._

- `class Finding` — One dangerous ``run:`` interpolation.
- `_context_of(expression_body: str) -> str` _(internal)_ — Extract the root context path from an expression body.
- `_is_safe(context: str) -> bool` _(internal)_ — Return whether *context* may be interpolated into a ``run:`` script.
- `_line_of(text: str, needle: str) -> int` _(internal)_ — Return the 1-based line of the first occurrence of *needle* in *text*.
- `scan_workflow_file(path: Path, rel: str) -> list[Finding]` — Scan one workflow file for dangerous ``run:`` interpolations.
- `scan_workflows(root: Path, workflows_dir: Path | None = None) -> tuple[list[Finding], bool]` — Scan every workflow file under *root*.
- `main() -> int` — Scan workflows for dangerous ``run:`` interpolations and write the log.

## `forge.version_surfaces`

> _The surfaces a forge install presents, read once for every checker._

- `read_json(path: Path) -> tuple[dict, str | None]` — Read a JSON object file. Returns (data, error_message_or_None).
- `pip_version() -> str | None` — Version of the installed ``forge-scripts`` package, or None if absent.
- `release_order_key(version: str) -> tuple[int, int, int, int] | None` — Return a sort key for *version* that places a dev build below its triple.
- `installed_behind_checkout(repo_root: Path) -> tuple[str, str] | None` — Return the installed and tagged versions when the install is behind.
- `hook_sidecar_version(repo_root: Path) -> str | None` — Forge version recorded in the git-hook sidecar, or None when absent.
- `editable_install_origin() -> Path | None` — Return the checkout an editable ``forge-scripts`` install points at.
- `_direct_url() -> dict[str, object] | None` _(internal)_ — Return the distribution's parsed ``direct_url.json``, or ``None``.
- `_resolved(path: Path) -> Path` _(internal)_ — Return *path* resolved, or unchanged when resolution fails.
- `safe_text(value: object) -> str | None` — Return *value* as text if it matches :data:`_SAFE_TEXT`, else a placeholder.

## `forge.vibe_metadata`

> _Identity metadata for Mistral Vibe unified session stores._

- `class VibeSessionMeta` — Identity of one Vibe session directory.
- `default_sessions_dir() -> Path` — The unified session store of the active Vibe home.
- `read_session_meta(session_dir: Path) -> VibeSessionMeta | None` — Read one session directory's identity.
- `_mapping(value: dict[str, Any] | None) -> dict[str, Any]` _(internal)_ — Return *value* when it is a dict, else an empty one.
- `_str_or_none(value: str | None) -> str | None` _(internal)_ — Return *value* when it is a non-empty string, else None.
- `_latest_runtime_state(session_dir: Path) -> dict[str, Any] | None` _(internal)_ — The ``runtime-state.json`` of the generation ``CURRENT`` points to.
- `_meta_json(session_dir: Path) -> dict[str, Any] | None` _(internal)_ — The root session's ``meta.json``, when present and parseable.
- `_frontmatter(text: str) -> dict[str, str]` _(internal)_ — Parse the YAML-ish frontmatter block at the start of *text*.

## `forge.vibe_sessions`

> _Agent-run stats from Mistral Vibe unified session journals._

- `class VibeRun` — One Vibe subagent session as profiler input.
- `runs_from_vibe_sessions(root: Path, sessions_dir: Path | None = None) -> dict[str, VibeRun]` — Every Vibe subagent session that ran in *root*'s checkout.
- `_belongs_to_repo(cwd: Path, root: Path, slug: str | None) -> bool` _(internal)_ — Whether a session's recorded *cwd* is a checkout of *root*'s repo.
- `main_sessions_from_vibe(root: Path, sessions_dir: Path | None = None) -> dict[str, SessionTokens]` — Every Vibe root (main) session that ran in *root*'s checkout.
- `parse_vibe_main_journal(session_dir: Path) -> SessionTokens | None` — Fold one root session's journal into per-skill token usage.
- `parse_vibe_journal(session_dir: Path) -> VibeRun | None` — Fold one session's journal records into a run.
- `_iter_jsonl(path: Path) -> Iterator[dict[str, Any]]` _(internal)_ — Yield the JSON objects in *path*, skipping lines that are not one.
- `class _JournalScan` _(internal)_ — Running state of one :func:`parse_vibe_journal` pass.
  - `record(self, run: VibeRun, record: dict[str, Any]) -> None` — Fold one journal record into *run*.
  - `finish(self, run: VibeRun) -> None` — Apply the fallback cumulative usage when no per-request usage was seen.
- `_projection_usage(payload: dict[str, Any]) -> dict[str, int]` _(internal)_ — The cumulative ``tokenUsage`` a projection_delta record carries.
- `class _MainJournalScan` _(internal)_ — Running state of one :func:`parse_vibe_main_journal` pass.
  - `record(self, record: dict[str, Any]) -> None` — Fold one journal record into the session being built.
  - `finish(self) -> SessionTokens` — Build the session, applying the cumulative-usage fallback.
- `class _SkillTally` _(internal)_ — One skill's summed usage; its first request sets the fixed context.
  - `add(self, usage: dict[str, Any]) -> None` — Add one completion's usage.
- `_skill_name(arguments_json: object) -> str | None` _(internal)_ — The skill id a ``skill`` tool call's arguments carry.
- `_mapping(value: dict[str, Any] | None) -> dict[str, Any]` _(internal)_ — Return *value* when it is a dict, else an empty one.
- `_record_ts(record: dict[str, Any]) -> datetime | None` _(internal)_ — One journal record's wall-clock time.
- `_find_ms(value: dict[str, Any] | None, key: str) -> int | float | None` _(internal)_ — Depth-first search for the first numeric *key* in a nested structure.
