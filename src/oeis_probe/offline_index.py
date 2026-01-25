from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .core import OeisHit, best_subsequence_match, eprint, open_text_maybe_gz, sort_hits


@dataclass(frozen=True)
class OfflineIndexMeta:
    k: int
    max_terms: int
    max_positions: int


def _parse_terms_from_rest(rest: str, max_terms: int) -> list[int]:
    out: list[int] = []
    for tok in rest.split(","):
        if not tok:
            continue
        try:
            out.append(int(tok))
        except ValueError:
            break
        if len(out) >= max_terms:
            break
    return out


def _make_grams(terms: Sequence[int], k: int, max_positions: int) -> list[tuple[int, str]]:
    grams: list[tuple[int, str]] = []
    if k <= 0:
        return grams
    limit = min(max_positions, max(0, len(terms) - k))
    for pos in range(0, limit + 1):
        g = ",".join(str(x) for x in terms[pos : pos + k])
        grams.append((pos, g))
    return grams


def init_index_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as con:
        con.execute("PRAGMA journal_mode=WAL;")
        con.execute("PRAGMA synchronous=NORMAL;")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS seq (
                aid TEXT PRIMARY KEY,
                data TEXT NOT NULL
            )
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS grams (
                gram TEXT NOT NULL,
                aid TEXT NOT NULL,
                pos INTEGER NOT NULL
            )
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_grams_gram ON grams(gram);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_grams_aid ON grams(aid);")
        con.commit()


def write_meta(db_path: Path, meta: OfflineIndexMeta) -> None:
    with sqlite3.connect(db_path) as con:
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", ("k", str(meta.k)))
        con.execute(
            "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", ("max_terms", str(meta.max_terms))
        )
        con.execute(
            "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
            ("max_positions", str(meta.max_positions)),
        )
        con.commit()


def read_meta(db_path: Path) -> OfflineIndexMeta:
    with sqlite3.connect(db_path) as con:
        rows = dict(con.execute("SELECT key, value FROM meta").fetchall())
    try:
        return OfflineIndexMeta(
            k=int(rows.get("k", "10")),
            max_terms=int(rows.get("max_terms", "200")),
            max_positions=int(rows.get("max_positions", "20")),
        )
    except Exception:
        return OfflineIndexMeta(k=10, max_terms=200, max_positions=20)


def build_offline_index(
    *,
    stripped_path: Path,
    index_db: Path,
    k: int = 10,
    max_terms: int = 200,
    max_positions: int = 20,
    limit: int | None = None,
    progress_every: int = 5000,
) -> None:
    """
    Build a lightweight SQLite index from OEIS stripped(.gz).

    Strategy:
      - store a prefix of each sequence (up to max_terms) in seq(aid,data)
      - store k-grams for early positions (0..max_positions) in grams(gram,aid,pos)

    This is meant as a fast candidate generator; it does NOT store full sequences.
    """
    init_index_db(index_db)
    write_meta(index_db, OfflineIndexMeta(k=k, max_terms=max_terms, max_positions=max_positions))

    seq_rows: list[tuple[str, str]] = []
    gram_rows: list[tuple[str, str, int]] = []

    def flush() -> None:
        nonlocal seq_rows, gram_rows
        if not seq_rows and not gram_rows:
            return
        with sqlite3.connect(index_db) as con:
            con.execute("PRAGMA journal_mode=WAL;")
            con.execute("PRAGMA synchronous=NORMAL;")
            if seq_rows:
                con.executemany("INSERT OR REPLACE INTO seq(aid,data) VALUES(?,?)", seq_rows)
            if gram_rows:
                con.executemany("INSERT INTO grams(gram,aid,pos) VALUES(?,?,?)", gram_rows)
            con.commit()
        seq_rows = []
        gram_rows = []

    scanned = 0
    with open_text_maybe_gz(stripped_path) as f:
        for line in f:
            if not line or line.startswith("#"):
                continue
            line = line.strip("\n")
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) < 2:
                continue
            aid = parts[0].strip()
            if not (aid.startswith("A") and len(aid) == 7):
                continue
            rest = parts[1].strip().replace(" ", "")
            terms = _parse_terms_from_rest(rest, max_terms=max_terms)
            if not terms:
                continue

            seq_rows.append((aid, ",".join(str(x) for x in terms)))

            for pos, gram in _make_grams(terms, k=k, max_positions=max_positions):
                gram_rows.append((gram, aid, pos))

            scanned += 1
            if progress_every and scanned % progress_every == 0:
                eprint(
                    f"[index] scanned={scanned} seq_rows={len(seq_rows)} gram_rows={len(gram_rows)}"
                )

            if len(seq_rows) >= 2000 or len(gram_rows) >= 20000:
                flush()

            if limit is not None and scanned >= limit:
                break

    flush()
    eprint(f"[index] done: sequences={scanned} db={index_db}")


def _candidate_counts(db_path: Path, grams: Sequence[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    with sqlite3.connect(db_path) as con:
        for g in grams:
            for (aid,) in con.execute("SELECT aid FROM grams WHERE gram = ?", (g,)).fetchall():
                counts[aid] = counts.get(aid, 0) + 1
    return counts


def search_offline_index(
    terms: Sequence[int],
    index_db: Path,
    *,
    max_hits: int = 10,
    rank: str = "strict",
    max_candidates: int = 400,
    grams_to_use: int = 3,
) -> list[OeisHit]:
    """
    Search using the SQLite index:
      - build a few grams from the query (defaults: first 3 grams)
      - fetch candidate A-numbers from grams table
      - load seq data prefix from seq table
      - compute best_subsequence_match and score

    If the query is shorter than k, returns empty.
    """
    meta = read_meta(index_db)
    k = meta.k
    if len(terms) < k:
        return []

    query_grams = [g for _, g in _make_grams(terms, k=k, max_positions=meta.max_positions)]
    query_grams = query_grams[: max(1, grams_to_use)]

    counts = _candidate_counts(index_db, query_grams)
    if not counts:
        return []

    cand = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:max_candidates]
    cand_aids = [aid for aid, _ in cand]

    hits: list[OeisHit] = []
    with sqlite3.connect(index_db) as con:
        for aid in cand_aids:
            row = con.execute("SELECT data FROM seq WHERE aid = ?", (aid,)).fetchone()
            if not row:
                continue
            data_str = str(row[0])
            data_terms = _parse_terms_from_rest(data_str, max_terms=meta.max_terms)
            mlen, mat = best_subsequence_match(data_terms, list(terms))
            denom = max(1, min(len(terms), len(data_terms)))
            score = mlen / denom
            hits.append(
                OeisHit(
                    a_number=aid,
                    name="",
                    offset="",
                    data_terms=data_terms,
                    match_len=mlen,
                    match_at=mat,
                    score=score,
                )
            )

    return sort_hits(hits, rank=rank)[:max_hits]
