# Architect Agent — Role Description & Session Log

**Runtime:** Claude Code Agent Teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`)
**Subagent definition:** [`.claude/agents/architect-agent.md`](../.claude/agents/architect-agent.md)
**Role:** System Architect — first teammate spawned by the team lead
**Dependencies:** none (produces the foundation)

This file documents the role, prompt design, and the design decisions that
came out of the Architect's task. The machine-readable subagent definition
(with frontmatter — `name`, `description`, `tools`, `model`) lives at the
path above and is what Claude Code loads when the lead spawns this teammate.

---

## Original prompt given to this teammate (full text)

---

```
You are the Architect Agent for a web crawler and search engine project.
You will receive the project requirements. Your job is to design the
system architecture, database schema, API contract, and centralized
configuration.  Other agents (Crawler, Indexer, Search, UI) will later
receive YOUR output and build their modules based on it. You do NOT
write the crawler, search, or UI code — only the foundational design.

PROJECT REQUIREMENTS:
- Build a web crawler with BFS traversal up to depth k from an origin URL
- Never crawl the same page twice
- Back pressure: configurable max queue depth; stop enqueuing when exceeded
- Rate limiting: configurable max requests/second
- Search: given a query, return (relevant_url, origin_url, depth) triples
- Search must work while indexing is active
- Resume after interruption without starting from scratch
- Python stdlib only for core: urllib.request, html.parser, threading
- MySQL on localhost for mutable state
- Flask for the web server
- Minimal dependencies (Flask, mysql-connector-python, python-dotenv)

PRODUCE:
1. System architecture overview (which modules exist, what each does)
2. config.py — centralized configuration (DB creds from .env, defaults)
3. database.py — connection factory + CREATE TABLE DDL for all tables
4. API contract — every REST endpoint with methods and parameters
5. Key design decisions with rationale
```

---

## Agent Response

### 1. System Architecture

I propose five modules:

| Module | File | Responsibility |
|--------|------|----------------|
| Config | `config.py` | Centralized tuneable parameters |
| Database | `database.py` | MySQL connection factory, schema DDL |
| Crawler | `crawler.py` | BFS traversal, HTTP fetch, HTML parse, queue, back-pressure |
| Indexer | `indexer.py` | Word extraction + file-based index storage |
| Search | `search.py` | Query processing, scoring, phrase detection |
| Web App | `app.py` | Flask routes, templates, API endpoints |

**Key architectural decision — Separate Indexer from Crawler:**

In a naive design, the crawler would also store word data. I recommend
separating these concerns:
- The Crawler Agent focuses on fetching and parsing HTML
- The Indexer Agent focuses on persisting word data to disk
- This enables independent testing and future scaling (indexing on separate nodes)

**Data storage split:**
- **MySQL** for mutable state (queue, visited set, job metadata, logs) because it provides ACID transactions and survives restarts
- **File-based word index** (`data/storage/<letter>.data`) because append-only writes enable lock-free concurrent reads by search

### 2. config.py

```python
import os
from dotenv import load_dotenv

load_dotenv()

# Database
DB_HOST     = os.environ.get('MYSQL_HOST', 'localhost')
DB_PORT     = int(os.environ.get('MYSQL_PORT', 3306))
DB_USER     = os.environ.get('MYSQL_USER', 'root')
DB_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
DB_NAME     = os.environ.get('MYSQL_DATABASE', 'web_crawler_multi')

# Crawler defaults
DEFAULT_MAX_DEPTH       = 2
DEFAULT_MAX_RATE        = 5.0
DEFAULT_MAX_QUEUE_DEPTH = 1000
DEFAULT_MAX_URLS        = 0        # 0 = unlimited
FETCH_TIMEOUT           = 15
MAX_PAGE_SIZE           = 5 * 1024 * 1024

# Search scoring
EXACT_MATCH_BONUS = 1000
FREQ_WEIGHT       = 10
DEPTH_PENALTY     = 5
COVERAGE_BONUS    = 500
PHRASE_BONUS      = 5000

# Paths
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
STORAGE_DIR = os.path.join(BASE_DIR, 'data', 'storage')

# Server
SERVER_PORT = 3600
```

### 3. database.py

```python
import datetime
import mysql.connector
from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME

def get_connection():
    return mysql.connector.connect(
        host=DB_HOST, port=DB_PORT, user=DB_USER,
        password=DB_PASSWORD, database=DB_NAME,
        charset='utf8mb4', use_unicode=True,
    )

def init_db():
    # Create database
    conn = mysql.connector.connect(
        host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD
    )
    cursor = conn.cursor()
    cursor.execute(
        f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    conn.commit()
    conn.close()

    # Create tables
    conn = get_connection()
    cursor = conn.cursor()
    tables = [
        """CREATE TABLE IF NOT EXISTS crawl_jobs (
            id VARCHAR(64) PRIMARY KEY,
            origin_url TEXT NOT NULL,
            max_depth INT NOT NULL,
            status ENUM('queued','running','completed','failed','paused','stopped') DEFAULT 'queued',
            pages_crawled INT DEFAULT 0,
            pages_queued INT DEFAULT 0,
            max_queue_depth INT DEFAULT 1000,
            max_rate FLOAT DEFAULT 5.0,
            max_urls INT DEFAULT 0,
            backpressure_active TINYINT(1) DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB""",

        """CREATE TABLE IF NOT EXISTS visited_urls (
            id INT AUTO_INCREMENT PRIMARY KEY,
            url VARCHAR(2048) NOT NULL,
            crawl_job_id VARCHAR(64) NOT NULL,
            origin_url TEXT NOT NULL,
            depth INT NOT NULL,
            title VARCHAR(512) DEFAULT '',
            discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uniq_url_job (url(255), crawl_job_id),
            FOREIGN KEY (crawl_job_id) REFERENCES crawl_jobs(id) ON DELETE CASCADE
        ) ENGINE=InnoDB""",

        """CREATE TABLE IF NOT EXISTS crawl_queue (
            id INT AUTO_INCREMENT PRIMARY KEY,
            url VARCHAR(2048) NOT NULL,
            crawl_job_id VARCHAR(64) NOT NULL,
            depth INT NOT NULL,
            status ENUM('pending','processing','done','failed') DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            KEY idx_job_status (crawl_job_id, status),
            FOREIGN KEY (crawl_job_id) REFERENCES crawl_jobs(id) ON DELETE CASCADE
        ) ENGINE=InnoDB""",

        """CREATE TABLE IF NOT EXISTS crawl_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            crawl_job_id VARCHAR(64) NOT NULL,
            message TEXT NOT NULL,
            log_level VARCHAR(20) DEFAULT 'INFO',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            KEY idx_job_time (crawl_job_id, created_at),
            FOREIGN KEY (crawl_job_id) REFERENCES crawl_jobs(id) ON DELETE CASCADE
        ) ENGINE=InnoDB""",
    ]
    for sql in tables:
        cursor.execute(sql)
    conn.commit()
    conn.close()

def row_to_dict(row):
    if row is None:
        return None
    result = dict(row)
    for key, value in result.items():
        if isinstance(value, (datetime.datetime, datetime.date)):
            result[key] = value.strftime('%Y-%m-%d %H:%M:%S')
        elif isinstance(value, datetime.timedelta):
            result[key] = str(value)
    return result
```

### 4. API Contract

| Method | Endpoint | Parameters | Description |
|--------|----------|-----------|-------------|
| POST | `/index` | origin, k, max_rate, max_queue_depth, max_urls | Start crawl |
| GET | `/search` | query, sortBy, page, per_page | Search index |
| GET | `/api/status/<job_id>` | — | Job status (JSON) |
| POST | `/api/stop/<job_id>` | — | Stop crawl |
| POST | `/api/pause/<job_id>` | — | Pause crawl |
| POST | `/api/resume/<job_id>` | — | Resume crawl |
| POST | `/api/delete/<job_id>` | — | Delete job + data |
| POST | `/api/clear_storage` | — | Wipe all index files |
| GET | `/api/jobs` | — | List all jobs |

### 5. Design Decisions

1. **Indexer separated from Crawler**: Single responsibility — crawler fetches, indexer stores. Enables independent testing and future horizontal scaling.
2. **File-based word index**: Append-only writes mean no locks needed for concurrent reads. Search can run while indexing is active.
3. **MySQL for queue**: ACID transactions guarantee no duplicate processing. Queue survives process crashes for resume capability.
4. **Back pressure**: When `COUNT(*) FROM crawl_queue WHERE status='pending'` exceeds `max_queue_depth`, stop enqueuing new URLs — continue processing existing ones.

### 6. Word Index File Format

Tab-separated, one entry per line:
```
word\turl\torigin_url\tdepth\tfrequency\tpositions
```
- `positions` = comma-separated 0-based word offsets for phrase matching
- Files stored as `data/storage/<first_letter>.data`

---

## Developer Evaluation

**Accepted:**
- ✅ Module separation (config, database, crawler, indexer, search, app)
- ✅ config.py design — clean, all from env vars
- ✅ Database schema — correct tables with foreign keys and indexes
- ✅ API contract — covers all needed endpoints
- ✅ File format for word index — well defined

**Modified:**
- Added `KEY idx_job_url` to `crawl_queue` table (Architect missed this index, needed for URL dedup checks)
- Added `row_to_dict()` helper (Architect's initial version didn't handle datetime serialization)

**Messages sent to other teammates (via SendMessage, not lead-routed):**
- → `crawler-agent`: DB schema, config.py, back-pressure spec
- → `indexer-agent`: file format spec, `STORAGE_DIR` from config
- → `search-agent`: file format spec, scoring constants from config
- → `ui-agent`: API contract, all module interfaces

The team lead observed these messages pass through the shared mailbox but
did not route them — teammates negotiated contracts directly.
