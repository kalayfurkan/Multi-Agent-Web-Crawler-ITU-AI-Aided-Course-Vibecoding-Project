# Crawler Agent — Role Description & Session Log

**Runtime:** Claude Code Agent Teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`)
**Subagent definition:** [`.claude/agents/crawler-agent.md`](../.claude/agents/crawler-agent.md)
**Role:** Web Crawling Specialist
**Dependencies:** `architect-agent` must have completed task 1

This file documents the role, prompt design, and the design decisions that
came out of the Crawler's task. The machine-readable subagent definition
lives at the path above. This teammate runs with `requirePlanApproval=true`
so the lead can verify `_normalize()` before it becomes a dependency for
`search-agent`.

---

## Inputs received (via shared task list + inbound SendMessage)

On spawn, this teammate received:
- From `architect-agent`: database schema (4 tables), config constants
  (`FETCH_TIMEOUT`, `MAX_PAGE_SIZE`, `STORAGE_DIR`), back-pressure spec,
  instruction to delegate word storage to `indexer-agent`
- From the shared task list: tasks #2 and #3 (HTMLContentExtractor and
  CrawlerEngine), claimed automatically once task #1 was marked complete

---

## Prompt Given to Agent

```
You are the Crawler Agent. You build the web crawling engine.

You have received the following from the Architect Agent:

DATABASE SCHEMA:
- crawl_jobs: id, origin_url, max_depth, status, pages_crawled, pages_queued,
  max_queue_depth, max_rate, max_urls, backpressure_active
- crawl_queue: url, crawl_job_id, depth, status (pending/processing/done/failed)
- visited_urls: url, crawl_job_id, origin_url, depth, title
- crawl_logs: crawl_job_id, message, log_level

CONFIG (from config.py):
- FETCH_TIMEOUT = 15 seconds
- MAX_PAGE_SIZE = 5MB
- STORAGE_DIR = data/storage/

CONSTRAINTS:
- Use urllib.request for HTTP (not requests/httpx)
- Use html.parser.HTMLParser for parsing (not BeautifulSoup/lxml)
- Use threading for concurrency (not asyncio)
- BFS traversal with MySQL-backed queue
- Back pressure: when pending queue > max_queue_depth, skip enqueuing new URLs
- Rate limiting: enforce min interval between requests based on max_rate
- Support pause/stop/resume lifecycle
- After extracting words from a page, call indexer.store_words(word_data, url, origin_url, depth)
  — do NOT implement word storage yourself, the Indexer Agent handles that

PRODUCE:
1. HTMLContentExtractor class (html.parser.HTMLParser subclass) that extracts:
   - All <a href> links (resolved to absolute URLs)
   - Visible text (skip script/style/noscript tags)
   - Page title
   - get_word_data() method returning {word: {'freq': int, 'positions': [int,...]}}

2. CrawlerEngine class with:
   - __init__(job_id, origin_url, max_depth, max_queue_depth, max_rate, max_urls, resume)
   - start() — launch daemon thread
   - stop(), pause(), unpause() — lifecycle
   - _run() — main BFS loop
   - _process_url() — fetch, parse, extract words, enqueue child links
   - _fetch() — HTTP GET with SSL, timeout, size limit
   - _enqueue_urls(), _dequeue(), _mark_queue() — MySQL queue ops
   - _is_visited(), _mark_visited(), _filter_new() — dedup
   - _is_backpressured() — check queue depth
   - _rate_limit() — sleep to enforce max rate
   - _log(), _update_status(), _sync_stats() — status/logging

3. Global registry: active_crawlers dict + crawlers_lock

Handle Unicode properly (Turkish İ character, NFKC normalization).
```

---

## Agent Response

The Crawler Agent produced `crawler.py` with 330+ lines of code. Key sections:

### HTMLContentExtractor
```python
class HTMLContentExtractor(HTMLParser):
    SKIP_TAGS = frozenset({'script', 'style', 'noscript', 'svg', 'iframe'})

    def __init__(self, base_url):
        super().__init__()
        self.base_url = base_url
        self.links = []
        self.text_parts = []
        self.title = ''
        self._in_title = False
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        # tracks skip depth for script/style, extracts href from <a> tags
        ...

    def get_word_data(self):
        # NFKC normalize, Turkish İ→i, extract tokens with regex
        text = ' '.join(self.text_parts)
        text = _normalize(text)
        tokens = re.findall(r'[^\W\d_]{2,}', text)
        # returns {word: {'freq': count, 'positions': [offsets]}}
```

### CrawlerEngine — key method: _process_url()
```python
def _process_url(self, url, depth):
    from indexer import store_words  # Indexer Agent's module

    if self._is_visited(url):
        self._mark_queue(url, 'done')
        return

    html = self._fetch(url)
    parser = HTMLContentExtractor(url)
    parser.feed(html)
    self._mark_visited(url, depth, parser.title)

    # DELEGATE TO INDEXER AGENT
    word_data = parser.get_word_data()
    store_words(word_data, url, self.origin_url, depth)

    if depth < self.max_depth:
        new_links = self._filter_new(parser.links)
        if not self._is_backpressured():
            self._enqueue_urls([(l, depth + 1) for l in new_links])
```

### Back-pressure implementation
```python
def _is_backpressured(self):
    cur.execute(
        "SELECT COUNT(*) FROM crawl_queue WHERE crawl_job_id=%s AND status='pending'",
        (self.job_id,),
    )
    pending = cur.fetchone()[0]
    if pending >= self.max_queue_depth:
        self.backpressure_active = True
        return True
    else:
        self.backpressure_active = False
        return False
```

---

## Developer Evaluation

**Accepted:**
- ✅ HTMLContentExtractor — correct skip-tag handling, link resolution, word extraction
- ✅ BFS loop with MySQL-backed queue
- ✅ Back-pressure implementation matches Architect's spec
- ✅ Rate limiting with min_interval sleep
- ✅ Pause/stop/resume lifecycle
- ✅ Delegates to `indexer.store_words()` as instructed
- ✅ Unicode/Turkish handling with _normalize()

**Issue found during integration:**
- The Crawler Agent initially used `from indexer import store_words` at module level, which would cause a circular import if indexer.py imports anything from crawler.py. 
- **Fix:** Moved the import inside `_process_url()` method (lazy import) to avoid circular dependency.

**Conflict with Architect Agent:**
- The Architect specified `KEY idx_job_url (crawl_job_id, url(255))` on crawl_queue, but the Crawler Agent's `_filter_new()` method does batch IN-queries on this table. The index is critical for performance.
- **Resolution:** Confirmed the index exists in database.py — no code change needed, but this showed why the agents need to share the schema.

**Messages sent to other teammates (via SendMessage):**
- → `indexer-agent`: `word_data` dict shape from `get_word_data()` + `store_words()` signature
- → `search-agent`: authoritative `_normalize()` implementation — copy verbatim
- → `ui-agent`: `CrawlerEngine` constructor signature + `active_crawlers` registry +
  resume edge case (pages_crawled/pages_queued not auto-restored)

These messages were delivered automatically by the Agent Teams mailbox; the
lead did not relay them. The `_normalize()` message was flagged as
authoritative so `search-agent` would copy it byte-for-byte rather than
paraphrase.
