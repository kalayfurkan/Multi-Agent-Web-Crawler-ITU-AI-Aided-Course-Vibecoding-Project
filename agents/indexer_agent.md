# Indexer Agent — Role Description & Session Log

**Runtime:** Claude Code Agent Teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`)
**Subagent definition:** [`.claude/agents/indexer-agent.md`](../.claude/agents/indexer-agent.md)
**Role:** Content Indexing Specialist
**Dependencies:** `architect-agent` (task 1) + `crawler-agent` (word_data contract)

This file documents the role, prompt design, and design decisions of the
Indexer. The machine-readable subagent definition lives at the path above.

---

## Inputs received (via inbound SendMessage)

**From `architect-agent`:**
- File format: `word\turl\torigin_url\tdepth\tfrequency\tpositions`
- Storage directory: `data/storage/<first_letter>.data`
- Append-only design requirement for concurrent read safety

**From `crawler-agent`:**
- `word_data` dict shape: `{word: {'freq': int, 'positions': [int, ...]}}`
- Function signature the Crawler expects: `store_words(word_data, url, origin_url, depth)`
- The Crawler will call this function inside a threading context, so it must be thread-safe

---

## Prompt Given to Agent

```
You are the Indexer Agent. You handle word data storage for a web crawler's
search index. You do NOT handle crawling or searching — only persisting
word data to files.

You have received the following specs from other agents:

FILE FORMAT (from Architect Agent):
  Tab-separated, one entry per line:
  word\turl\torigin_url\tdepth\tfrequency\tpositions
  - positions = comma-separated 0-based word offsets
  - Files stored as data/storage/<first_letter>.data
  - Append-only: never overwrite, only append new lines
  - This enables lock-free reads by the Search Agent

DATA INPUT (from Crawler Agent):
  word_data = {
      'python': {'freq': 5, 'positions': [3, 17, 42, 88, 120]},
      'crawler': {'freq': 2, 'positions': [10, 55]},
      ...
  }
  Called as: store_words(word_data, url, origin_url, depth)
  Called from a threading context — must be thread-safe

CONFIG:
  STORAGE_DIR is imported from config.py

PRODUCE:
1. store_words(word_data, url, origin_url, depth) function
   - Group entries by first letter to minimize file open/close
   - Use threading.Lock for thread safety
   - Append lines in the specified tab-separated format

2. clean_storage_for_origin(origin_url) function
   - Remove all lines from .data files where origin column matches
   - Called when a crawl job is deleted
   - Can read/rewrite entire files (not append-only for this op)

Keep it simple. No classes needed — just module-level functions and a lock.
```

---

## Agent Response

```python
"""
File-based word indexer.
Produced by: Indexer Agent
"""

import os
import threading
from config import STORAGE_DIR

_file_lock = threading.Lock()


def store_words(word_data: dict, url: str, origin_url: str, depth: int):
    """Persist word frequencies and positions to the file-based index."""
    by_letter: dict[str, list] = {}
    for word, info in word_data.items():
        ch = word[0]
        if ch.isalpha():
            by_letter.setdefault(ch, []).append(
                (word, info['freq'], info['positions'])
            )

    with _file_lock:
        for letter, entries in by_letter.items():
            path = os.path.join(STORAGE_DIR, f'{letter}.data')
            with open(path, 'a', encoding='utf-8') as fh:
                for word, freq, positions in entries:
                    pos_str = ','.join(str(p) for p in positions)
                    fh.write(
                        f'{word}\t{url}\t{origin_url}\t{depth}\t{freq}\t{pos_str}\n'
                    )


def clean_storage_for_origin(origin_url: str):
    """Remove all index entries belonging to a given origin URL."""
    if not os.path.isdir(STORAGE_DIR):
        return
    for fname in os.listdir(STORAGE_DIR):
        if not fname.endswith('.data'):
            continue
        fpath = os.path.join(STORAGE_DIR, fname)
        try:
            with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
            kept = [l for l in lines if l.split('\t')[2:3] != [origin_url]]
            if len(kept) != len(lines):
                with open(fpath, 'w', encoding='utf-8') as f:
                    f.writelines(kept)
        except Exception:
            pass
```

---

## Developer Evaluation

**Accepted:**
- ✅ Function signature matches what the Crawler Agent expects
- ✅ File format matches the Architect's spec exactly
- ✅ Thread-safe with `threading.Lock`
- ✅ Groups by letter to minimize I/O
- ✅ `clean_storage_for_origin()` works correctly

**Issue found:**
- The Indexer Agent initially proposed using **per-letter locks** (one lock per file) for better concurrency. However, the developer decided a single global lock was simpler and sufficient since writes are fast (just appending text). Per-letter locks add complexity without measurable benefit at this scale.
- **Decision:** Kept single `_file_lock` as shown above.

**Cross-agent verification:**
- Verified the Crawler Agent's `store_words()` call signature matches this implementation ✅
- Verified the Search Agent (next) can parse the tab-separated format ✅
- Verified `clean_storage_for_origin()` will be called by UI Agent's delete endpoint ✅

**Messages sent to other teammates (via SendMessage):**
- → `search-agent`: final line format `word\turl\torigin\tdepth\tfreq\tpositions` + sample line
- → `ui-agent`: `clean_storage_for_origin(origin_url)` signature for delete endpoint
