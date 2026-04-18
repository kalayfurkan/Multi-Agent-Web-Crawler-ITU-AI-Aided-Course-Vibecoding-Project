# Search Agent — Role Description & Session Log

**Runtime:** Claude Code Agent Teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`)
**Subagent definition:** [`.claude/agents/search-agent.md`](../.claude/agents/search-agent.md)
**Role:** Search & Ranking Specialist
**Dependencies:** `indexer-agent` (line format) + `crawler-agent` (`_normalize()`)

Runs with `requirePlanApproval=true` so the lead can confirm the copied
`_normalize()` is byte-for-byte identical to the Crawler's before code is
written. A paraphrased version here silently breaks Turkish/Unicode matching.

---

## Inputs received (via inbound SendMessage + config.py read)

**From `architect-agent`:**
- Scoring constants: EXACT_MATCH_BONUS=1000, FREQ_WEIGHT=10, DEPTH_PENALTY=5, COVERAGE_BONUS=500, PHRASE_BONUS=5000
- These are in config.py and should be imported

**From `indexer-agent`:**
- File format: `word\turl\torigin_url\tdepth\tfrequency\tpositions`
- Files at: `data/storage/<first_letter>.data`
- Files are append-only — safe to read without locks while Indexer is writing

**From `crawler-agent`:**
- Authoritative `_normalize()` source (NFKC + Turkish İ→i + lowercase)
- Instruction: copy verbatim, do not paraphrase

---

## Prompt Given to Agent

```
You are the Search Agent. You implement the search/ranking function.
You do NOT crawl or index — you only READ the existing index files
and return ranked results.

INDEX FILE FORMAT (from Indexer Agent):
  Tab-separated lines in data/storage/<letter>.data:
  word\turl\torigin_url\tdepth\tfrequency\tpositions
  - positions = comma-separated 0-based word offsets
  - Files are append-only. You can read them without locks.

SCORING CONSTANTS (from Architect Agent, in config.py):
  EXACT_MATCH_BONUS = 1000
  FREQ_WEIGHT = 10
  DEPTH_PENALTY = 5
  COVERAGE_BONUS = 500   (per additional matched query word beyond the first)
  PHRASE_BONUS = 5000     (per occurrence of exact phrase)

NORMALIZATION (from Crawler Agent):
  Use NFKC normalization + replace Turkish İ (U+0130) with 'i' + lowercase
  This must match exactly how the Crawler normalizes words during indexing

PRODUCE a search.py with:
1. search(query, sort_by='relevance', page=1, per_page=20) → (results, total)
   - Parse query into normalized words
   - For each word, read data/storage/<first_letter>.data
   - Build aggregated scores per (url, origin, depth) key
   - Two-pass scoring:
     Pass 1: Base score = (freq × FREQ_WEIGHT) + EXACT_MATCH_BONUS - (depth × DEPTH_PENALTY)
     Pass 2: Coverage bonus for multi-word, phrase bonus for consecutive positions
   - Sort by relevance/depth/frequency
   - Paginate and return

2. Phrase detection: check if query words appear at consecutive positions
   - e.g., "web crawler" matches if word "web" at position 5 and "crawler" at position 6

3. Each result dict must contain:
   relevant_url, origin_url, depth, relevance_score, frequency, matched_words, phrase_frequency
```

---

## Agent Response

The Search Agent produced `search.py` with the following key components:

### Normalization (matching Crawler Agent's implementation)
```python
def _normalize(text):
    text = unicodedata.normalize('NFKC', text)
    text = text.replace('\u0130', 'i')   # İ → i
    return text.lower()
```

### Phrase detection
```python
def _count_phrase_occurrences(positions_by_word, query_words):
    if len(query_words) < 2:
        return 0
    first = query_words[0]
    if first not in positions_by_word:
        return 0
    count = 0
    for start in positions_by_word[first]:
        ok = True
        for offset, w in enumerate(query_words[1:], 1):
            if (start + offset) not in positions_by_word.get(w, set()):
                ok = False
                break
        if ok:
            count += 1
    return count
```

### Two-pass search
```python
def search(query, sort_by='relevance', page=1, per_page=20):
    words = re.findall(r'[^\W\d_]{2,}', _normalize(query))

    # Pass 1: collect per-word scores
    for word in words:
        filepath = os.path.join(STORAGE_DIR, f'{word[0]}.data')
        with open(filepath, 'r', encoding='utf-8', errors='replace') as fh:
            for line in fh:
                parts = line.split('\t')
                if _normalize(parts[0]) != word:
                    continue
                score = (freq * FREQ_WEIGHT) + EXACT_MATCH_BONUS - (depth * DEPTH_PENALTY)
                # aggregate into (url, origin, depth) key

    # Pass 2: multi-word bonuses
    for entry in results:
        if matched > 1:
            entry['relevance_score'] += (matched - 1) * COVERAGE_BONUS
        pf = _count_phrase_occurrences(entry['_positions'], words)
        entry['relevance_score'] += pf * PHRASE_BONUS
```

---

## Developer Evaluation

**Accepted:**
- ✅ Two-pass scoring approach — clean and correct
- ✅ Phrase detection using consecutive positions
- ✅ Normalization matches Crawler Agent's `_normalize()` exactly
- ✅ File reading matches Indexer Agent's format exactly
- ✅ Pagination and sorting work correctly
- ✅ Lock-free reads for concurrent search during indexing

**Issue found — inconsistent normalization:**
- The Search Agent initially implemented `_normalize()` WITHOUT the Turkish İ handling (`text.replace('\u0130', 'i')`). This would cause Turkish words indexed by the Crawler to not match during search.
- **Fix:** Developer copied the exact `_normalize()` function from the Crawler Agent to ensure consistency.
- **Lesson:** When two agents need identical behavior, the orchestrator must verify they match.

**Cross-agent verification:**
- Verified scoring constants imported from config.py (Architect Agent) ✅
- Verified file format parsing matches Indexer Agent's write format ✅
- Verified normalization matches Crawler Agent's word extraction ✅
- Verified return format matches what UI Agent expects ✅

**Conflict with `architect-agent` (resolved via direct SendMessage):**
- `architect-agent` initially proposed storing words in MySQL for simplicity.
- `search-agent` messaged back arguing that file-based storage with
  lock-free reads is necessary for concurrent search during indexing.
- The two teammates converged in the mailbox; the lead ratified the
  decision by approving the revised plan.
- **Resolution:** File-based index kept as the authoritative design.

## Message sent to other teammates

- → `ui-agent`: result-dict schema for rendering
  (`relevant_url`, `origin_url`, `depth`, `relevance_score`, `frequency`,
  `matched_words`, `phrase_frequency`)
