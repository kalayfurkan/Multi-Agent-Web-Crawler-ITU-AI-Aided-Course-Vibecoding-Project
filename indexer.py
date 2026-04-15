"""
File-based word indexer — stores word frequencies and positions.

Produced by: Indexer Agent
Purpose:     Persist extracted word data to append-only files so that the
             Search Agent can read them concurrently without locks.

File format (tab-separated, one entry per line):
    word    url    origin    depth    frequency    positions

``positions`` is a comma-separated list of 0-based word offsets in the
original page text, enabling phrase/proximity matching at search time.
"""

import os
import threading

from config import STORAGE_DIR

# A single lock protects all file writes.  Since each write is a fast
# append, this doesn't create a bottleneck.  For production scale,
# per-letter locks could be used instead.
_file_lock = threading.Lock()


def store_words(word_data: dict, url: str, origin_url: str, depth: int):
    """Persist word frequencies and positions to the file-based index.

    Parameters
    ----------
    word_data : dict
        Mapping of ``word -> {'freq': int, 'positions': [int, ...]}``,
        as returned by ``HTMLContentExtractor.get_word_data()``.
    url : str
        The URL of the page that was crawled.
    origin_url : str
        The origin URL that started this crawl job.
    depth : int
        How many hops from the origin this page was discovered at.
    """
    # Group entries by first letter to minimise file open/close cycles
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
    """Remove all index entries that belong to a given origin URL.

    Called by the UI Agent when a crawl job is deleted, so the search
    index stays consistent with the database state.
    """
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
