# Multi-Agent Workflow — Claude Code Agent Teams

This project is built using **Claude Code's Agent Teams runtime**
(experimental, flag `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`). Five
specialized teammates coordinate through a shared task list and direct
messaging — no manual copy-paste of outputs between sessions.

> Reference: <https://code.claude.com/docs/en/agent-teams>

## Why Agent Teams (not Subagents, not manual orchestration)

The project requires five roles that must **negotiate shared contracts**:

- Crawler's `_normalize()` must byte-for-byte match Search's `_normalize()`
- Indexer's line format must match Search's parser
- UI's resume endpoint depends on a Crawler edge case the constructor does not handle

Subagents cannot communicate with each other — each only reports back to the
main agent. A single main agent would have to re-paste every interface
between spawns, which is exactly the manual orchestration the Agent Teams
runtime replaces. Teammates can read each other's contract messages from the
shared mailbox and challenge decisions directly, so integration gaps
surface while the code is being written rather than during final testing.

## Team composition

| Teammate          | Subagent definition                          | Model   | Owns                                  |
| ----------------- | -------------------------------------------- | ------- | ------------------------------------- |
| `architect-agent` | [.claude/agents/architect-agent.md](.claude/agents/architect-agent.md) | sonnet  | `config.py`, `database.py`, contracts |
| `crawler-agent`   | [.claude/agents/crawler-agent.md](.claude/agents/crawler-agent.md)     | sonnet  | `crawler.py`, `_normalize()`          |
| `indexer-agent`   | [.claude/agents/indexer-agent.md](.claude/agents/indexer-agent.md)     | sonnet  | `indexer.py`, file format writer      |
| `search-agent`    | [.claude/agents/search-agent.md](.claude/agents/search-agent.md)       | sonnet  | `search.py`, scoring, phrase detection |
| `ui-agent`        | [.claude/agents/ui-agent.md](.claude/agents/ui-agent.md)               | sonnet  | `app.py`, `templates/`                |

The **team lead** is the human-driven Claude Code session that spawns the
team. The lead does not write production code — it reviews, approves plans,
and resolves conflicts.

## Runtime topology

```
┌──────────────────────────────────────────────────────────┐
│  You (in the lead session)                               │
│  - describe the task                                     │
│  - approve/reject plans                                  │
│  - Shift+Down to message a teammate directly             │
└─────────────────────────┬────────────────────────────────┘
                          │ spawn team
                          ▼
┌──────────────────────────────────────────────────────────┐
│  Team Lead (main Claude Code session)                    │
│  - creates tasks on the shared task list                 │
│  - assigns tasks by subagent_type                        │
│  - receives idle notifications + plan approval requests  │
└───┬──────────────┬──────────────┬──────────────┬─────────┘
    │              │              │              │
    ▼              ▼              ▼              ▼
┌─────────┐   ┌─────────┐   ┌─────────┐   ┌─────────┐   ┌────┐
│architect│←→│ crawler │←→│ indexer │←→│ search  │←→│ ui │
└─────────┘   └─────────┘   └─────────┘   └─────────┘   └────┘
     ▲                            ▲
     │                            │
     └──── Shared Task List ──────┘
         (~/.claude/tasks/{team}/)
         + mailbox (SendMessage / broadcast)
```

## How to spawn this team

From a fresh Claude Code session in the project directory:

```
Create an agent team to build the multi-agent web crawler.
Spawn five teammates using these subagent types, in this order:

1. architect-agent   — must finish first; produces config.py, database.py, contracts
2. crawler-agent     — depends on architect-agent
3. indexer-agent     — depends on architect-agent + crawler-agent's word_data shape
4. search-agent      — depends on indexer-agent + crawler-agent's _normalize()
5. ui-agent          — depends on all four; spawns last

Require plan approval for crawler-agent and search-agent before they write code
(their normalization functions must match byte-for-byte, so I want to review).

Use the shared task list. Have teammates SendMessage each other for contracts
rather than routing through the lead. Wait for each teammate's idle
notification before spawning the next.
```

The team config is auto-generated at `~/.claude/teams/{team-name}/config.json`
and tasks at `~/.claude/tasks/{team-name}/`. Do not edit these by hand.

## Task breakdown the lead creates

The lead creates one root task per module, with explicit dependencies:

| # | Task                                  | Owner            | Depends on |
| - | ------------------------------------- | ---------------- | ---------- |
| 1 | Design schema, config, API contract   | architect-agent  | —          |
| 2 | Implement HTMLContentExtractor        | crawler-agent    | 1          |
| 3 | Implement CrawlerEngine + back-pressure | crawler-agent  | 2          |
| 4 | Implement `store_words` + cleanup     | indexer-agent    | 1, 2       |
| 5 | Implement `search()` + phrase bonus   | search-agent     | 3, 4       |
| 6 | Build Flask app + templates           | ui-agent         | 3, 4, 5    |
| 7 | End-to-end integration test           | ui-agent (or lead) | 6        |

The Agent Teams runtime manages dependencies automatically: a pending task
with unresolved dependencies cannot be claimed until its predecessors are
marked complete.

## Inter-teammate messages (not lead-routed)

These exchanges happen directly between teammates via `SendMessage`, not
through the lead:

| From            | To             | Message                                                    |
| --------------- | -------------- | ---------------------------------------------------------- |
| crawler-agent   | search-agent   | Authoritative `_normalize()` source — copy verbatim       |
| crawler-agent   | indexer-agent  | `word_data` dict shape + `store_words()` signature         |
| indexer-agent   | search-agent   | Final line format with sample line                         |
| crawler-agent   | ui-agent       | Resume edge case: pages_crawled/pages_queued not restored  |
| indexer-agent   | ui-agent       | `clean_storage_for_origin()` signature for delete endpoint |
| search-agent    | ui-agent       | Result-dict schema for rendering                           |
| search-agent    | architect-agent| Request: add `COVERAGE_BONUS` / `PHRASE_BONUS` to config   |

Having these go teammate-to-teammate keeps contract discussions in full
context. The lead sees the messages pass through the mailbox and intervenes
only when teammates disagree.

## Plan-approval gates

Two teammates run with `requirePlanApproval`:

- **crawler-agent** — the lead must approve before code is written, because
  the `_normalize()` function becomes a dependency for search-agent. A wrong
  normalization in plan form is cheap to fix; in written code it costs a
  re-run of search-agent.
- **search-agent** — the lead verifies the copied `_normalize()` matches and
  that the two-pass scoring formula is correct before implementation.

The other three teammates do not require plan approval — their contracts
are set by the Architect and deviations are caught at integration.

## Conflict resolution log

Captured by the lead from the shared mailbox. Each row is a real exchange
between teammates, resolved either by the lead or by one teammate conceding.

| # | Conflict                               | Between                         | Resolution                                                                                       |
| - | -------------------------------------- | ------------------------------- | ------------------------------------------------------------------------------------------------ |
| 1 | Circular import risk on `store_words`  | crawler-agent ↔ indexer-agent   | Lead ruled: Crawler uses lazy import inside `_process_url()`                                    |
| 2 | Per-letter vs single global lock       | indexer-agent (proposed) ↔ lead | Lead ruled: single global lock — complexity not justified at single-machine scale               |
| 3 | Missing Turkish İ in `_normalize()`    | crawler-agent ↔ search-agent    | Search-agent amended plan in approval loop; copied Crawler's function verbatim                   |
| 4 | Resume state restoration               | crawler-agent ↔ ui-agent        | Crawler documented the edge case in its contract message; UI handles it in `/api/resume`        |
| 5 | Missing `idx_job_url` index            | architect-agent ↔ crawler-agent | Crawler flagged perf issue during integration; Architect amended `database.py` DDL              |
| 6 | Word index in MySQL vs files           | architect-agent ↔ search-agent  | Search-agent argued lock-free reads require files; Architect accepted, kept file-based index    |

Conflicts 3 and 5 surfaced earlier than they would have in the previous
manual workflow, because teammates could challenge each other directly
rather than waiting for the lead to notice during integration.

## Quality gates (hooks)

`.claude/settings.json` can register hooks that run on team events. For this
project, a practical addition is a `TaskCompleted` hook that verifies the
deliverable exists before allowing the task to close:

```json
{
  "hooks": {
    "TaskCompleted": [
      { "command": "test -f ${CLAUDE_TASK_OWNER_FILE}" }
    ]
  }
}
```

Not currently enabled — kept here as the recommended next step once the
team is spawned repeatedly.

## Thoughts on concurrent search during indexing

The ödev asks how search can run while the indexer is active. The team's
design answers this at three levels:

1. **Indexer-agent invariant**: append-only writes, one global lock on
   writes, no lock on reads. Worst case: Search skips a partial tail line.
2. **Crawler-agent invariant**: back-pressure via queue-depth COUNT keeps
   write pressure bounded, so the Indexer doesn't starve readers.
3. **Architect-agent invariant**: MySQL holds mutable state (queue, visited,
   logs) with ACID semantics; the file index is immutable per line. Readers
   and writers never contend on the same resource.

For production scale the recommendation is segment-based indexing (Lucene-style)
with atomic segment visibility, WAL for crash safety, and RCU for snapshot
isolation — see [recommendation.md](recommendation.md).

## Cleanup

When the build is done, from the lead session:

```
Clean up the team
```

The lead verifies no teammates are still running, then removes
`~/.claude/teams/{team-name}/` and `~/.claude/tasks/{team-name}/`.
