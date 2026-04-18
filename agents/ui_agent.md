# UI Agent — Role Description & Session Log

**Runtime:** Claude Code Agent Teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`)
**Subagent definition:** [`.claude/agents/ui-agent.md`](../.claude/agents/ui-agent.md)
**Role:** User Interface & API Integrator — the only teammate that imports
from every other module
**Dependencies:** all four other teammates must have completed their tasks

This teammate claims task #6 from the shared task list only after tasks
#3 (CrawlerEngine), #4 (store_words), and #5 (search) are marked complete.
The Agent Teams runtime enforces this — the UI task is blocked until its
dependencies close.

---

## Inputs received (via inbound SendMessage)

**From `architect-agent`:**
- API contract (9 endpoints)
- config.py: SERVER_PORT, STORAGE_DIR
- database.py: init_db(), get_connection(), row_to_dict()

**From `crawler-agent`:**
- `CrawlerEngine` class constructor: `(job_id, origin_url, max_depth, max_queue_depth, max_rate, max_urls, resume)`
- `active_crawlers` dict + `crawlers_lock` for lifecycle management
- Methods: `.start()`, `.stop()`, `.pause()`, `.unpause()`

**From `indexer-agent`:**
- `clean_storage_for_origin(origin_url)` — call when deleting a job

**From `search-agent`:**
- `search(query, sort_by, page, per_page)` → `(results_list, total_count)`
- Result dict keys: relevant_url, origin_url, depth, relevance_score, frequency, matched_words, phrase_frequency

---

## Prompt Given to Agent

```
You are the UI Agent. You build the Flask web application that ties all
other agents' modules together. You are the ONLY agent that imports from
all other modules.

IMPORTS YOU NEED:
  from database import init_db, get_connection, row_to_dict  # Architect Agent
  from crawler import CrawlerEngine, active_crawlers, crawlers_lock  # Crawler Agent
  from indexer import clean_storage_for_origin  # Indexer Agent
  from search import search as do_search  # Search Agent
  from config import STORAGE_DIR, SERVER_PORT  # Architect Agent

API CONTRACT (from Architect Agent):
  POST /index — start crawl (params: origin, k, max_rate, max_queue_depth, max_urls)
  GET /search — search (params: query, sortBy, page, per_page)
  GET /api/status/<job_id> — JSON status for polling
  POST /api/stop/<job_id>, /api/pause/<job_id>, /api/resume/<job_id>
  POST /api/delete/<job_id> — delete job, call clean_storage_for_origin()
  POST /api/clear_storage — wipe all .data files
  GET /api/jobs — list all jobs

PAGES:
  / — crawler form + previous jobs list
  /status — all jobs overview
  /status/<job_id> — live-updating job detail (poll every 2s)
  /search — search input + results

CRAWLER ENGINE INTERFACE (from Crawler Agent):
  engine = CrawlerEngine(job_id, origin, k, max_queue, max_rate, max_urls)
  engine.start()  # launches daemon thread
  engine.stop() / engine.pause() / engine.unpause()

  For resume: create CrawlerEngine with resume=True, set pages_crawled/pages_queued from DB

THEME:
  Neon-green on dark background. Use CSS variables:
  --neon: #39ff14, --bg: #0a0a0f
  Fonts: JetBrains Mono (mono), Space Grotesk (body)

PRODUCE:
1. app.py — Flask application with all routes
2. templates/base.html — base layout with neon theme CSS
3. templates/crawler.html — crawl form + job list
4. templates/status.html — all jobs dashboard
5. templates/job_status.html — single job detail with live logs and polling JS
6. templates/search.html — search interface with pagination and "I'm Feeling Lucky"
```

---

## Agent Response

The UI Agent produced `app.py` (240 lines) and 5 HTML templates.

### Key integration points in app.py:

```python
# All imports from other agents
from database import init_db, get_connection, row_to_dict     # Architect
from crawler import CrawlerEngine, active_crawlers, crawlers_lock  # Crawler
from indexer import clean_storage_for_origin                    # Indexer
from search import search as do_search                          # Search
from config import STORAGE_DIR, SERVER_PORT                     # Architect
```

### Delete endpoint — calls Indexer Agent's cleanup:
```python
@app.route('/api/delete/<job_id>', methods=['POST'])
def api_delete(job_id):
    # Get origin before deleting
    origin = job['origin_url']
    # Delete from DB
    cur.execute("DELETE FROM crawl_jobs WHERE id=%s", (job_id,))
    # Delegate storage cleanup to Indexer Agent
    clean_storage_for_origin(origin)
```

### Resume — reconstructs CrawlerEngine from DB state:
```python
@app.route('/api/resume/<job_id>', methods=['POST'])
def api_resume(job_id):
    engine = CrawlerEngine(
        job_id, job['origin_url'], job['max_depth'],
        job['max_queue_depth'], job['max_rate'],
        job.get('max_urls', 0), resume=True,
    )
    engine.pages_crawled = job['pages_crawled']
    engine.pages_queued = job['pages_queued']
    engine.start()
```

---

## Developer Evaluation

**Accepted:**
- ✅ All imports match the interfaces defined by their respective agents
- ✅ API endpoints match the Architect's contract exactly
- ✅ Resume logic correctly uses CrawlerEngine constructor from Crawler Agent
- ✅ Delete correctly calls Indexer Agent's clean_storage_for_origin()
- ✅ Search correctly calls Search Agent's search() function
- ✅ Templates render neon-green theme with proper styling

**Issues found during integration:**

1. **Import name collision:** The UI Agent initially imported `search` directly (`from search import search`) without aliasing. This shadowed the Flask blueprint potential. Fixed with `from search import search as do_search`.

2. **Missing STORAGE_DIR for clear_storage:** The UI Agent initially forgot to import STORAGE_DIR from config. The `/api/clear_storage` endpoint needs it to list files. Fixed by adding the import.

3. **Resume edge case:** The Crawler Agent's `CrawlerEngine` constructor doesn't restore `pages_crawled` and `pages_queued` from DB on resume. The UI Agent must set these manually after construction:
   ```python
   engine.pages_crawled = job['pages_crawled']
   engine.pages_queued = job['pages_queued']
   ```
   This was a coordination gap between the Crawler and UI agents that the developer caught and fixed.

**Final cross-agent integration test:**
- Started crawl on example.com → Crawler Agent fetched pages ✅
- Crawler called Indexer Agent's store_words() → data appeared in .data files ✅
- Search Agent read .data files → returned results ✅
- UI Agent displayed everything correctly ✅
- Delete called Indexer Agent's cleanup → data removed ✅
