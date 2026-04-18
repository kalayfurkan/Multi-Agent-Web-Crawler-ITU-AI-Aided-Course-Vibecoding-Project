# Multi-Agent Web Crawler & Search Engine

A Python-based web crawler and real-time search engine built with **Flask** and **MySQL**, developed using **Claude Code's Agent Teams runtime** (experimental). Five specialized teammates coordinate through a shared task list and direct inter-agent messaging — not sequential prompt sessions.

---

## Multi-Agent Architecture

Runtime: Claude Code Agent Teams — see the docs at <https://code.claude.com/docs/en/agent-teams>. Enabled via [`.claude/settings.json`](.claude/settings.json) with `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`.

| Teammate | Subagent definition | Output files |
|-------|---------------|-------------|
| **architect-agent** | [.claude/agents/architect-agent.md](.claude/agents/architect-agent.md) | `config.py`, `database.py` |
| **crawler-agent** | [.claude/agents/crawler-agent.md](.claude/agents/crawler-agent.md) | `crawler.py` |
| **indexer-agent** | [.claude/agents/indexer-agent.md](.claude/agents/indexer-agent.md) | `indexer.py` |
| **search-agent** | [.claude/agents/search-agent.md](.claude/agents/search-agent.md) | `search.py` |
| **ui-agent** | [.claude/agents/ui-agent.md](.claude/agents/ui-agent.md) | `app.py`, `templates/` |

Each teammate has an independent context window and communicates with other teammates directly via the built-in `SendMessage` tool — not by routing every message through the lead. Tasks are coordinated through a shared task list at `~/.claude/tasks/{team-name}/`, with dependency-aware claiming.

Role descriptions and full session logs (prompts, design decisions, conflict-resolution history) live in the [`agents/`](agents/) directory. The full runtime workflow — spawn command, plan-approval gates, inter-agent message log, conflict resolution — is documented in [`multi_agent_workflow.md`](multi_agent_workflow.md).

### Spawning the team

From a fresh Claude Code session in this directory (v2.1.32+):

```
Create an agent team to build the multi-agent web crawler. Spawn five
teammates using subagent types architect-agent, crawler-agent, indexer-agent,
search-agent, ui-agent (in that order, with dependencies). Require plan
approval for crawler-agent and search-agent. Use the shared task list and
have teammates SendMessage each other for contracts.
```

```
┌──────────────────────────────────────────────────────────┐
│              Team Lead (Claude Code session)             │
│   spawns team • assigns tasks • approves plans           │
└──────────────────────┬───────────────────────────────────┘
                       │
                       ▼
          ┌─────────── Shared Task List ───────────┐
          │     ~/.claude/tasks/{team-name}/       │
          └─┬──────┬──────┬──────┬──────┬──────────┘
            │      │      │      │      │
            ▼      ▼      ▼      ▼      ▼
        ┌──────┐┌──────┐┌──────┐┌──────┐┌──────┐
        │archi-││craw- ││index-││search││ ui-  │
        │tect  ││ler   ││er    ││      ││      │
        └──────┘└──────┘└──────┘└──────┘└──────┘
           ▲       ▲       ▲       ▲       ▲
           └───────┴───────┴───────┴───────┘
                SendMessage (teammate-to-teammate)
```

---

## Setup & Installation

### Prerequisites

- **Python 3.9+**
- **MySQL 8.0+** running on localhost
- **pip** (Python package manager)

### Steps

```bash
# 1. Navigate to the project directory
cd crawler-multi-agent

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure database credentials
#    Copy the example and fill in your MySQL password:
cp .env.example .env
#    Edit .env with your MYSQL_PASSWORD

# 4. Start the application
python app.py
```

The server starts at **http://localhost:3600** and automatically creates the `web_crawler_multi` database and all required tables on first run.

### Environment Variables

All configuration is done through `.env` (or environment variables):

| Variable         | Default              | Description                     |
|------------------|----------------------|---------------------------------|
| `MYSQL_HOST`     | `localhost`          | MySQL server host               |
| `MYSQL_PORT`     | `3306`               | MySQL server port               |
| `MYSQL_USER`     | `root`               | MySQL username                  |
| `MYSQL_PASSWORD` | *(empty)*            | MySQL password                  |
| `MYSQL_DATABASE` | `web_crawler_multi`  | Database name (auto-created)    |

---

## Architecture

The system is composed of four runtime layers, each owned by a different teammate:

```
┌─────────────────┐      ┌───────────┐      ┌──────────────────┐
│   Flask Web UI  │─────▶│   MySQL   │◀─────│  Crawler Thread  │
│   (ui-agent)    │      │           │      │  (crawler-agent) │
│   port 3600     │      │ • jobs    │      │                  │
│                 │      │ • queue   │      │  urllib.request  │
│  /index (POST)  │      │ • visited │      │  html.parser     │
│  /search (GET)  │      │ • logs    │      │  threading       │
│  /status (GET)  │      │           │      │                  │
└────────┬────────┘      └───────────┘      └────────┬─────────┘
         │                                           │
         │          ┌─────────────────────┐          │
         │          │   indexer-agent     │          │
         └─────────▶│  data/storage/      │◀─────────┘
          (search)  │  a.data … z.data    │  (store_words)
                    │  (word index +      │
                    │   positional data)  │
                    └─────────────────────┘
                              │
                    ┌─────────┴─────────┐
                    │    search-agent   │
                    │  (reads .data     │
                    │   files at query  │
                    │   time)           │
                    └───────────────────┘
```

### Key Design Decisions

| Concern | Solution | Owner |
|---------|----------|-------|
| **Modular design** | Indexer separated from Crawler as independent module | architect-agent |
| **Centralized config** | All constants in `config.py` | architect-agent |
| **Duplicate prevention** | MySQL `UNIQUE` constraint + in-query check | crawler-agent |
| **Back pressure** | Queue depth monitoring, skip new links when over limit | crawler-agent |
| **Rate limiting** | Minimum interval between HTTP requests | crawler-agent |
| **Thread safety** | `threading.Lock` for file writes | indexer-agent |
| **Live search** | Append-only files, lock-free reads | indexer-agent + search-agent |
| **Phrase matching** | Stored word positions, consecutive check | indexer-agent + search-agent |
| **Resume** | Queue/visited persist in MySQL, re-create thread | crawler-agent |
| **Real-time UI** | 2-second polling with auto-updating | ui-agent |

---

## Features & Usage

### 1. Start a Crawl

**UI:** Go to http://localhost:3600, fill in the form, click **Start Crawl**.

**API:**
```bash
curl -X POST http://localhost:3600/index \
  -H "Content-Type: application/json" \
  -d '{"origin": "https://en.wikipedia.org/wiki/Python", "k": 2, "max_rate": 5, "max_queue_depth": 1000, "max_urls": 50}'
```

| Parameter         | Description                                    | Default |
|-------------------|------------------------------------------------|---------|
| `origin`          | Starting URL                                   | —       |
| `k`               | Maximum crawl depth (hops from origin)         | `2`     |
| `max_rate`        | Max HTTP requests per second                   | `5`     |
| `max_queue_depth` | Queue depth threshold for back-pressure        | `1000`  |
| `max_urls`        | Stop after visiting this many pages (0 = no limit) | `0` |

### 2. Search Indexed Pages

**UI:** Go to http://localhost:3600/search, type a query, click **Search**.

**API:**
```bash
curl "http://localhost:3600/search?query=python&sortBy=relevance"
```

Response:
```json
{
  "query": "python",
  "total_results": 42,
  "results": [
    {
      "relevant_url": "https://en.wikipedia.org/wiki/Python",
      "origin_url": "https://en.wikipedia.org/wiki/Python",
      "depth": 0,
      "relevance_score": 2150,
      "frequency": 115,
      "matched_words": ["python"],
      "phrase_frequency": 0
    }
  ]
}
```

**Relevance scoring (3 layers):**

| Layer | Formula | Purpose |
|-------|---------|---------| 
| Base score | `(frequency × 10) + 1000 − (depth × 5)` | Per-word exact match score |
| Coverage bonus | `+500` per additional matched word | Rewards multi-word coverage |
| Phrase bonus | `+5000 × phrase_frequency` | Rewards exact phrase adjacency |

### 3. Monitor System State

- **Dashboard:** http://localhost:3600/status — all jobs overview
- **Job Detail:** http://localhost:3600/status/{job_id} — live-updating progress, queue stats, back-pressure status, and logs
- **Controls:** Pause / Resume / Stop / Delete buttons available on each job

### 4. Resume After Interruption

If the server stops while a crawl is running, the pending queue and visited URLs remain in MySQL. Navigate to the job's status page and click **Resume** to continue from where it left off.

---

## Project Structure

```
crawler-multi-agent/
├── .claude/
│   ├── settings.json            # Enables CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS
│   └── agents/                  # Subagent definitions (runtime)
│       ├── architect-agent.md   # frontmatter: name, description, tools, model
│       ├── crawler-agent.md
│       ├── indexer-agent.md
│       ├── search-agent.md
│       └── ui-agent.md
├── agents/                      # Role descriptions + session logs (humans)
│   ├── architect_agent.md       # Prompt, design decisions, conflict log
│   ├── crawler_agent.md
│   ├── indexer_agent.md
│   ├── search_agent.md
│   └── ui_agent.md
├── templates/                   # Jinja2 HTML templates (ui-agent)
│   ├── base.html                # Base layout with neon-green theme
│   ├── crawler.html             # Start crawl + job list page
│   ├── status.html              # All jobs dashboard
│   ├── job_status.html          # Single job detail with live logs
│   └── search.html              # Search interface with results
├── data/storage/                # Generated word index files (gitignored)
├── app.py                       # Flask application (ui-agent)
├── config.py                    # Centralized configuration (architect-agent)
├── crawler.py                   # Crawler engine (crawler-agent)
├── database.py                  # DB connection & schema (architect-agent)
├── indexer.py                   # Word indexer (indexer-agent)
├── search.py                    # Search engine (search-agent)
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment variable template
├── product_prd.md               # Product requirements document
├── recommendation.md            # Production deployment recommendations
└── multi_agent_workflow.md      # Multi-agent workflow documentation
```

---

## Native Libraries Used

| Purpose | Library | Owner |
|---------|---------|-------|
| HTTP requests | `urllib.request` | crawler-agent |
| HTML parsing | `html.parser.HTMLParser` | crawler-agent |
| Concurrency | `threading` | crawler-agent + indexer-agent |
| URL handling | `urllib.parse` | crawler-agent |
| SSL | `ssl` | crawler-agent |
| Unicode | `unicodedata`, `re` | crawler-agent + search-agent |
