# Multi-Agent Workflow Documentation

This document describes the actual multi-agent AI development process used
to build the Web Crawler & Search Engine. Each agent was run as an
**independent prompt session** with only the information it needed. The
developer (human) orchestrated the flow, reviewed outputs, and resolved
conflicts between agents.

---

## Development Process Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                        DEVELOPER (Orchestrator)                     │
│  - Defines agent roles and prompts                                  │
│  - Passes outputs between agents                                    │
│  - Reviews each agent's output before passing to the next           │
│  - Resolves conflicts and integration issues                        │
│  - Makes final decisions                                            │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
          ┌────────────────────┼────────────────────┐
          │                    │                    │
     Phase 1              Phase 2-4             Phase 5
          │                    │                    │
   ┌──────▼──────┐    ┌───────▼────────┐    ┌─────▼──────┐
   │  Architect  │    │Crawler/Indexer/ │    │     UI     │
   │   Agent     │───▶│  Search Agents  │───▶│   Agent    │
   │             │    │  (parallel)     │    │            │
   │ config.py   │    │ crawler.py      │    │ app.py     │
   │ database.py │    │ indexer.py      │    │ templates/ │
   │ API contract│    │ search.py       │    │            │
   └─────────────┘    └────────────────┘    └────────────┘
```

**Tool used for all agents:** Claude (Antigravity IDE), each run as a
separate, isolated prompt with only the relevant context.

---

## Phase 1 — Architect Agent

**Goal:** Establish the foundation that all other agents build upon.

**Prompt given:** (see full prompt in [`agents/architect_agent.md`](agents/architect_agent.md))

Summarized as:
> "You are the Architect Agent. Design the system architecture, produce
> config.py, database.py, and an API contract. Other agents will build
> on YOUR output."

**What the agent received:** Only the raw project requirements (no code).

**What the agent produced:**
1. Module breakdown: config → database → crawler → indexer → search → app
2. `config.py` with centralized constants
3. `database.py` with schema DDL for 4 tables
4. API contract with 9 endpoints
5. Word index file format specification

**Key decision by this agent:** Separate the Indexer from the Crawler.
The rationale: single responsibility per module, independent testability,
and future horizontal scaling.

**Developer modifications to agent output:**
- Added `KEY idx_job_url` index to `crawl_queue` (agent missed this)
- Added `row_to_dict()` datetime serialization helper

**What was forwarded to next agents:**
- Crawler Agent: DB schema + config + back-pressure spec
- Indexer Agent: file format spec + STORAGE_DIR
- Search Agent: scoring constants + file format
- UI Agent: API contract + all module interfaces

---

## Phase 2 — Crawler Agent

**Goal:** Build the BFS web crawling engine.

**Prompt given:** (see full prompt in [`agents/crawler_agent.md`](agents/crawler_agent.md))

**What the agent received:**
- Architect Agent's DB schema (pasted into prompt)
- Architect Agent's config constants
- Instruction to call `indexer.store_words()` — NOT implement storage

**What the agent produced:**
- `HTMLContentExtractor` class (html.parser.HTMLParser subclass)
- `CrawlerEngine` class with full BFS loop, queue, back-pressure, rate limiting
- Global `active_crawlers` registry

**Key design by this agent:** Back-pressure uses SQL COUNT on pending queue.
When count ≥ limit, new URLs are skipped but existing queue continues draining.

**Integration issue found:**
The agent imported `from indexer import store_words` at module level. This
would cause a circular import if indexer ever needed anything from crawler.
**Developer fix:** Moved import inside `_process_url()` as a lazy import.

---

## Phase 3 — Indexer Agent

**Goal:** Build the file-based word storage module.

**Prompt given:** (see full prompt in [`agents/indexer_agent.md`](agents/indexer_agent.md))

**What the agent received:**
- Architect Agent's file format spec
- Crawler Agent's `word_data` dict shape and expected function signature

**What the agent produced:**
- `store_words()` function matching Crawler Agent's call signature
- `clean_storage_for_origin()` for delete operations
- Thread-safe file I/O with `threading.Lock`

**Agent proposal rejected:**
The Indexer Agent initially proposed per-letter locks (one lock per file)
for better concurrency. Developer decided a single global lock was simpler
and sufficient for single-machine scale. Per-letter locks add complexity
without measurable benefit.

**Cross-agent verification:**
- Crawler Agent's `store_words()` call ↔ Indexer Agent's function signature ✅
- Indexer Agent's file format ↔ Search Agent's parser ↅ (verified in Phase 4)

---

## Phase 4 — Search Agent

**Goal:** Build the search/ranking function.

**Prompt given:** (see full prompt in [`agents/search_agent.md`](agents/search_agent.md))

**What the agent received:**
- Indexer Agent's file format
- Architect Agent's scoring constants
- Crawler Agent's `_normalize()` behavior description

**What the agent produced:**
- `search()` function with two-pass scoring
- `_count_phrase_occurrences()` for phrase detection
- `_normalize()` matching Crawler Agent's implementation

**Critical issue found — normalization mismatch:**
The Search Agent initially implemented `_normalize()` WITHOUT the Turkish İ
handling (`text.replace('\u0130', 'i')`). This meant Turkish words indexed
by the Crawler would NOT match during search.

**Developer fix:** Copied the exact `_normalize()` from the Crawler Agent's
code to ensure byte-for-byte identical behavior.

**Lesson learned:** When two agents need identical behavior (e.g., text
normalization), the orchestrator must explicitly verify they match. Simply
describing the behavior in the prompt is insufficient — the implementation
must be checked.

---

## Phase 5 — UI Agent

**Goal:** Build the Flask app that integrates all modules.

**Prompt given:** (see full prompt in [`agents/ui_agent.md`](agents/ui_agent.md))

**What the agent received:**
- Architect Agent's API contract
- Crawler Agent's `CrawlerEngine` constructor + registry
- Indexer Agent's `clean_storage_for_origin()` signature
- Search Agent's `search()` signature + return format

**What the agent produced:**
- `app.py` with all Flask routes
- 5 Jinja2 HTML templates with neon-green theme

**Integration issues found:**

1. **Import aliasing:** Agent imported `from search import search` without
   aliasing, which could shadow other uses. Fixed to `from search import search as do_search`.

2. **Missing config import:** Agent forgot to import `STORAGE_DIR` from
   config — needed for the `/api/clear_storage` endpoint.

3. **Resume coordination gap:** The Crawler Agent's `CrawlerEngine` doesn't
   auto-restore `pages_crawled`/`pages_queued` on resume. The UI Agent must
   manually set these from DB values after constructing the engine. Neither
   agent documented this requirement — the developer caught it during testing.

---

## Conflict Resolution Log

| # | Conflict | Agents Involved | Resolution |
|---|----------|----------------|------------|
| 1 | Circular import risk | Crawler ↔ Indexer | Developer moved import to lazy (inside method) |
| 2 | Per-letter vs global lock | Indexer (proposed) vs Developer | Developer chose global lock for simplicity |
| 3 | Turkish İ normalization | Crawler ↔ Search | Developer copied exact function to ensure match |
| 4 | Resume state restoration | Crawler ↔ UI | Developer added manual state setting in UI Agent |
| 5 | Missing DB index | Architect ↔ Crawler | Developer added idx_job_url index |

---

## Information Flow Between Agents

This table shows exactly what information moved between agents:

| From | To | Data Passed | How |
|------|----|-------------|-----|
| Architect | Crawler | DB schema DDL, config constants, back-pressure spec | Pasted into Crawler Agent's prompt |
| Architect | Indexer | File format spec, STORAGE_DIR path | Pasted into Indexer Agent's prompt |
| Architect | Search | Scoring constants, file format | Pasted into Search Agent's prompt |
| Architect | UI | API contract (9 endpoints) | Pasted into UI Agent's prompt |
| Crawler | Indexer | `word_data` dict shape, function signature | Pasted into Indexer Agent's prompt |
| Crawler | Search | `_normalize()` behavior description | Pasted into Search Agent's prompt |
| Crawler | UI | CrawlerEngine constructor, active_crawlers | Pasted into UI Agent's prompt |
| Indexer | Search | Confirmed file format | Pasted into Search Agent's prompt |
| Indexer | UI | `clean_storage_for_origin()` signature | Pasted into UI Agent's prompt |
| Search | UI | `search()` return format | Pasted into UI Agent's prompt |

---

## Final Integration & Testing

After all 5 agents produced their code, the developer:

1. **Placed all files** in the project directory
2. **Ran `python app.py`** — server started on port 3600 ✅
3. **Crawled example.com** — 2 pages crawled, word data stored ✅
4. **Searched for "example"** — correct results returned ✅
5. **Verified real-time polling** — job status updates every 2 seconds ✅
6. **Tested resume** — stopped and resumed a crawl successfully ✅

---

## Thoughts on Concurrent Search During Indexing

The system supports searching while the indexer is still crawling:

1. **Append-only index files**: The Indexer Agent only appends, never overwrites
2. **Lock-free reads**: The Search Agent reads without locks — at worst it
   misses a partially-written line
3. **No shared mutable state**: Crawler writes to MySQL, Indexer writes to
   files, Search reads files — zero contention

For production scale:
- Use segment-based indexing (like Lucene) for atomic visibility
- Use write-ahead log for crash safety
- Use read-copy-update for snapshot isolation
