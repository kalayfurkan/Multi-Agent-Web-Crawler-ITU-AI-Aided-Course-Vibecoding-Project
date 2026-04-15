"""
Centralized configuration for the Web Crawler & Search Engine.

Produced by: Architect Agent
Purpose:     Single source of truth for all tuneable parameters.
             Every other module imports from here instead of
             hard-coding values.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Database ──────────────────────────────────────────────────────────────
DB_HOST     = os.environ.get('MYSQL_HOST', 'localhost')
DB_PORT     = int(os.environ.get('MYSQL_PORT', 3306))
DB_USER     = os.environ.get('MYSQL_USER', 'root')
DB_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
DB_NAME     = os.environ.get('MYSQL_DATABASE', 'web_crawler_multi')

# ── Crawler defaults ─────────────────────────────────────────────────────
DEFAULT_MAX_DEPTH       = 2
DEFAULT_MAX_RATE        = 5.0      # requests per second
DEFAULT_MAX_QUEUE_DEPTH = 1000
DEFAULT_MAX_URLS        = 0        # 0 = unlimited
FETCH_TIMEOUT           = 15       # seconds
MAX_PAGE_SIZE           = 5 * 1024 * 1024   # 5 MB

# ── Search scoring ───────────────────────────────────────────────────────
EXACT_MATCH_BONUS = 1000
FREQ_WEIGHT       = 10
DEPTH_PENALTY     = 5
COVERAGE_BONUS    = 500     # per additional matched query word
PHRASE_BONUS      = 5000    # per occurrence of the exact phrase

# ── Paths ─────────────────────────────────────────────────────────────────
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
STORAGE_DIR = os.path.join(BASE_DIR, 'data', 'storage')

# ── Server ────────────────────────────────────────────────────────────────
SERVER_PORT = 3600
