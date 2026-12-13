# The agent audit table prints a word count the hard cap does not use, so a doc under cap reads as over

- surface: forge-audit-agents
- release: forge 23.4.0
- seen: 2026-12-08
- branch: main

## Evidence

`code_health/audit_agents.log` summary table:

    | issue-triage                    |  1531 |     5 | medium=2                 |

FOUNDATION §11: "a **HARD ceiling of 1500 words** — test-enforced, a
violation fails the suite". 1531 > 1500, so the table says the doc is
over a cap whose violation fails the suite.

It is not over. `forge-precommit --only agent_word_cap` PASSES, and the
two measures differ by construction:

    cap-measure (gate): 1473 vs HARD 1500
    table-measure     : 1531

`_check_word_count` (`src/forge/audit/agents.py:280-282`) strips the
template-mandated `Output style (always)` block before counting — "not
authored content — exclude it from the budget". The table column counts
`body_no_code` without that strip.

Same defect in the skill table: `agents.py:1142` counts the unstripped
`body`, while `_check_skill_word_count` strips at 1087. Fixing the agent
table alone leaves the skill table wrong.

## What it costs

A reader seeing 1531 beside a documented 1500 cap concludes the doc is
over cap and the gate is broken. The table is where forge points for
this number — §11: both ceilings "are measured by `forge-audit-agents`
over agent and skill docs alike (`code_health/audit_agents.log`)" — so
it is the first place anyone checks, and the one place the distinction
is invisible.

A table number crossing 1500 while the gate stays green trains a reader
to stop trusting the gate.

## What would fix it

Print the cap measure in the `words` column, since that is the number
the ceilings are about, and put the unstripped count elsewhere or drop
it. Failing that, name the column for what it holds and state the cap
measure beside it — the table already has a severity column that says
`medium=2` for the soft ceiling, so a `1473/1500` form would carry
both without a second column.
