# Multi-Agent Web Crawler & Search Engine

A Python-based web crawler and real-time search engine built with **Flask** and **MySQL**, developed using a **multi-agent AI workflow**. Five specialized AI agents collaborated to design and implement different components of the system.

---

## Multi-Agent Architecture

This project demonstrates a multi-agent AI development workflow where each agent is responsible for a distinct system component:

| Agent | Responsibility | Output Files |
|-------|---------------|-------------|
| **Architect Agent** | System design, DB schema, configuration | `config.py`, `database.py` |
| **Crawler Agent** | BFS web crawl, HTTP fetch, HTML parse, back-pressure | `crawler.py` |
| **Indexer Agent** | Word extraction, file-based index storage | `indexer.py` |
| **Search Agent** | Query processing, relevance scoring, phrase detection | `search.py` |
| **UI Agent** | Flask routes, Jinja2 templates, real-time polling | `app.py`, `templates/` |

Each agent's definition, prompt, and design decisions are documented in the [`agents/`](agents/) directory. The full workflow is described in [`multi_agent_workflow.md`](multi_agent_workflow.md).

```
┌──────────────────┐
│  Architect Agent  │ ← System design & contracts
└────────┬─────────┘
    ┌────┴────┬──────────┬───────────┐
    ▼         ▼          ▼           ▼
┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐
│Crawler │→│Indexer │→│Search  │ │  UI    │
│Agent   │ │Agent   │ │Agent   │ │ Agent  │
└────────┘ └────────┘ └────────┘ └────────┘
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

The system is composed of four layers, each produced by a different agent:

```
┌─────────────────┐      ┌───────────┐      ┌──────────────────┐
│   Flask Web UI  │─────▶│   MySQL   │◀─────│  Crawler Thread  │
│   (UI Agent)    │      │           │      │  (Crawler Agent) │
│   port 3600     │      │ • jobs    │      │                  │
│                 │      │ • queue   │      │  urllib.request   │
│  /index (POST)  │      │ • visited │      │  html.parser     │
│  /search (GET)  │      │ • logs    │      │  threading       │
│  /status (GET)  │      │           │      │                  │
└────────┬────────┘      └───────────┘      └────────┬─────────┘
         │                                           │
         │          ┌─────────────────────┐           │
         │          │  Indexer Agent       │           │
         └─────────▶│  data/storage/      │◀──────────┘
          (search)  │  a.data … z.data    │  (store_words)
                    │  (word index +      │
                    │   positional data)  │
                    └─────────────────────┘
                              │
                    ┌─────────┴─────────┐
                    │  Search Agent      │
                    │  (reads .data      │
                    │   files at query   │
                    │   time)            │
                    └───────────────────┘
```

### Key Design Decisions

| Concern | Solution | Agent |
|---------|----------|-------|
| **Modular design** | Indexer separated from Crawler as independent module | Architect |
| **Centralized config** | All constants in `config.py` | Architect |
| **Duplicate prevention** | MySQL `UNIQUE` constraint + in-query check | Crawler |
| **Back pressure** | Queue depth monitoring, skip new links when over limit | Crawler |
| **Rate limiting** | Minimum interval between HTTP requests | Crawler |
| **Thread safety** | `threading.Lock` for file writes | Indexer |
| **Live search** | Append-only files, lock-free reads | Indexer + Search |
| **Phrase matching** | Stored word positions, consecutive check | Indexer + Search |
| **Resume** | Queue/visited persist in MySQL, re-create thread | Crawler |
| **Real-time UI** | 2-second polling with auto-updating | UI |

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
├── agents/                      # Agent definitions and prompts
│   ├── architect_agent.md       # System architecture decisions
│   ├── crawler_agent.md         # Crawler agent description
│   ├── indexer_agent.md         # Indexer agent description
│   ├── search_agent.md          # Search agent description
│   └── ui_agent.md              # UI agent description
├── templates/                   # Jinja2 HTML templates (UI Agent)
│   ├── base.html                # Base layout with neon-green theme
│   ├── crawler.html             # Start crawl + job list page
│   ├── status.html              # All jobs dashboard
│   ├── job_status.html          # Single job detail with live logs
│   └── search.html              # Search interface with results
├── data/storage/                # Generated word index files (gitignored)
├── app.py                       # Flask application (UI Agent)
├── config.py                    # Centralized configuration (Architect Agent)
├── crawler.py                   # Crawler engine (Crawler Agent)
├── database.py                  # DB connection & schema (Architect Agent)
├── indexer.py                   # Word indexer (Indexer Agent)
├── search.py                    # Search engine (Search Agent)
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment variable template
├── product_prd.md               # Product requirements document
├── recommendation.md            # Production deployment recommendations
└── multi_agent_workflow.md      # Multi-agent workflow documentation
```

---

## Native Libraries Used

| Purpose | Library | Agent |
|---------|---------|-------|
| HTTP requests | `urllib.request` | Crawler |
| HTML parsing | `html.parser.HTMLParser` | Crawler |
| Concurrency | `threading` | Crawler + Indexer |
| URL handling | `urllib.parse` | Crawler |
| SSL | `ssl` | Crawler |
| Unicode | `unicodedata`, `re` | Crawler + Search |
