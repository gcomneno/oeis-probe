from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from .core import (
    load_names_map,
    DEFAULT_CACHE_TTL_DAYS,
    DEFAULT_OEIS_BASE,
    OeisCache,
    hits_from_online_json,
    hits_to_jsonable,
    mismatch_details,
    oeis_fetch_by_id_online,
    oeis_search_offline_stripped,
    oeis_search_online,
    parse_terms,
    pretty_print_hits,
)
from .offline_index import build_offline_index, search_offline_index


def _default_cache_db() -> Path:
    # ~/.cache/oeis_probe/oeis_cache.sqlite
    return Path.home() / ".cache" / "oeis_probe" / "oeis_cache.sqlite"


def _probe_online_once(
    terms: Sequence[int],
    *,
    oeis_base: str,
    timeout: float,
    cache: Optional[OeisCache],
    cache_ttl_days: int,
    max_hits: int,
    rank: str,
) -> List:
    payload = oeis_search_online(
        terms,
        oeis_base=oeis_base,
        timeout=timeout,
        cache=cache,
        cache_ttl_days=cache_ttl_days,
    )
    return hits_from_online_json(terms, payload, max_hits=max_hits)


def _probe_online_relax(
    terms: Sequence[int],
    *,
    oeis_base: str,
    timeout: float,
    cache: Optional[OeisCache],
    cache_ttl_days: int,
    max_hits: int,
    rank: str,
    min_match_len: int,
) -> List:
    """
    Relax online search by shortening the query prefix until OEIS returns hits,
    then keep only hits with match_len >= min_match_len.
    """
    for n in range(len(terms), max(min_match_len, 1) - 1, -1):
        prefix = list(terms[:n])
        hits = _probe_online_once(
            prefix,
            oeis_base=oeis_base,
            timeout=timeout,
            cache=cache,
            cache_ttl_days=cache_ttl_days,
            max_hits=max_hits,
            rank=rank,
        )
        if hits:
            # Re-score vs full terms and filter by match_len
            # We recompute by calling hits_from_online_json again would require payload; keep as is:
            # best effort: use existing hits but enforce match_len >= min_match_len.
            return [h for h in hits if h.match_len >= min_match_len][:max_hits]
    return []


def cmd_probe(ns: argparse.Namespace) -> int:
    terms = parse_terms(ns.terms)

    # cache is online-only
    cache = None
    if not ns.no_cache:
        cache = OeisCache(Path(ns.cache_db))
    rank = ns.rank

    hits = []

    # OFFLINE via index (fast candidates)
    if ns.offline_index is not None:
        hits.extend(
            search_offline_index(
                terms,
                Path(ns.offline_index),
                max_hits=ns.max_hits,
                rank=rank,
                max_candidates=ns.index_max_candidates,
                grams_to_use=ns.index_grams,
            )
        )

    # OFFLINE via stripped scan (fallback / optional merge)
    if ns.offline_stripped is not None:
        hits.extend(
            oeis_search_offline_stripped(
                terms,
                Path(ns.offline_stripped),
                names_path=Path(ns.offline_names) if ns.offline_names else None,
                max_hits=ns.max_hits,
                rank=rank,
            )
        )

    # ONLINE
    if not ns.no_online:
        try:
            if ns.relax_online:
                hits.extend(
                    _probe_online_relax(
                        terms,
                        oeis_base=ns.oeis_base,
                        timeout=float(ns.timeout),
                        cache=cache,
                        cache_ttl_days=int(ns.cache_ttl_days),
                        max_hits=ns.max_hits,
                        rank=rank,
                        min_match_len=int(ns.min_match_len),
                    )
                )
            else:
                hits.extend(
                    _probe_online_once(
                        terms,
                        oeis_base=ns.oeis_base,
                        timeout=float(ns.timeout),
                        cache=cache,
                        cache_ttl_days=int(ns.cache_ttl_days),
                        max_hits=ns.max_hits,
                        rank=rank,
                    )
                )
        except Exception as ex:
            print(f"[warn] online lookup failed: {ex}", file=sys.stderr)

    # Dedup by A-number, keeping the best score/match_len in current order
    best = {}
    for h in hits:
        prev = best.get(h.a_number)
        if prev is None or (h.score, h.match_len) > (prev.score, prev.match_len):
            best[h.a_number] = h
    hits = list(best.values())

    # sort hits using the same rank rule
    from .core import sort_hits
    hits = sort_hits(hits, rank=rank)[: ns.max_hits]

    
    # If we have a names file, fill missing names (also for index hits)
    if ns.offline_names:
        try:
            names_map = load_names_map(Path(ns.offline_names))
            hits = [
                h if h.name else type(h)(
                    a_number=h.a_number,
                    name=names_map.get(h.a_number, ""),
                    offset=h.offset,
                    data_terms=h.data_terms,
                    match_len=h.match_len,
                    match_at=h.match_at,
                    score=h.score,
                )
                for h in hits
            ]
        except Exception:
            pass

pretty_print_hits(terms, hits, show_terms=len(terms))

    if ns.explain_top and hits:
        top = hits[0]
        d = mismatch_details(terms, top)
        if d.get("status") == "mismatch":
            qi = int(d["query_index"])
            got = d["got"]
            exp = d["expected"]
            at = d["match_at"]
            hay = d["hay_index"]
            print(
                f"[explain] top {top.a_number}: first mismatch at query[{qi}] (#{qi+1}) -> got {got}; expected {exp} (hit data index {hay})",
                file=sys.stderr,
            )
        elif d.get("status") == "full_match":
            print(f"[explain] top {top.a_number}: full match", file=sys.stderr)
        else:
            print(f"[explain] top {top.a_number}: no alignment", file=sys.stderr)

    if ns.json_out:
        Path(ns.json_out).write_text(json.dumps(hits_to_jsonable(hits), indent=2), encoding="utf-8")

    return 0


def cmd_fetch(ns: argparse.Namespace) -> int:
    cache = None
    if not ns.no_cache:
        cache = OeisCache(Path(ns.cache_db))
    payload = oeis_fetch_by_id_online(
        ns.a_number,
        oeis_base=ns.oeis_base,
        timeout=float(ns.timeout),
        cache=cache,
        cache_ttl_days=int(ns.cache_ttl_days),
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def cmd_index(ns: argparse.Namespace) -> int:
    build_offline_index(
        stripped_path=Path(ns.stripped),
        index_db=Path(ns.out),
        k=int(ns.k),
        max_terms=int(ns.max_terms),
        max_positions=int(ns.max_positions),
        limit=int(ns.limit) if ns.limit is not None else None,
        progress_every=int(ns.progress_every),
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="oeis-probe", description="Tiny OEIS helper for sequence fingerprinting.")
    sub = p.add_subparsers(dest="cmd", required=False)

    # probe (default)
    p.add_argument("terms", nargs="?", help='Comma or space separated integer terms, e.g. "0,1,1,2,3,5"')
    p.add_argument("--max-hits", type=int, default=10)
    p.add_argument("--rank", choices=["strict", "prefer-early"], default="strict")
    p.add_argument("--oeis-base", default=DEFAULT_OEIS_BASE)
    p.add_argument("--timeout", type=float, default=10.0)

    # online controls
    p.add_argument("--no-online", action="store_true")
    p.add_argument("--relax-online", action="store_true")
    p.add_argument("--min-match-len", type=int, default=1)

    # cache controls
    p.add_argument("--cache-db", default=str(_default_cache_db()))
    p.add_argument("--cache-ttl-days", type=int, default=DEFAULT_CACHE_TTL_DAYS)
    p.add_argument("--no-cache", action="store_true")

    # offline controls
    p.add_argument("--offline-stripped", default=None)
    p.add_argument("--offline-names", default=None)

    # offline index controls
    p.add_argument("--offline-index", default=None, help="SQLite offline index created by 'oeis-probe index'.")
    p.add_argument("--index-max-candidates", type=int, default=400)
    p.add_argument("--index-grams", type=int, default=3)

    # output
    p.add_argument("--json-out", default=None)
    p.add_argument("--explain-top", action="store_true")

    # subcommand: fetch
    p_fetch = sub.add_parser("fetch", help="Fetch OEIS JSON by A-number.")
    p_fetch.add_argument("a_number")
    p_fetch.add_argument("--oeis-base", default=DEFAULT_OEIS_BASE)
    p_fetch.add_argument("--timeout", type=float, default=10.0)
    p_fetch.add_argument("--cache-db", default=str(_default_cache_db()))
    p_fetch.add_argument("--cache-ttl-days", type=int, default=DEFAULT_CACHE_TTL_DAYS)
    p_fetch.add_argument("--no-cache", action="store_true")

    # subcommand: index
    p_index = sub.add_parser("index", help="Build a lightweight SQLite index from stripped(.gz).")
    p_index.add_argument("--stripped", required=True, help="Path to stripped or stripped.gz")
    p_index.add_argument("--out", required=True, help="Output SQLite DB path")
    p_index.add_argument("--k", type=int, default=10, help="k-gram length (default: 10)")
    p_index.add_argument("--max-terms", type=int, default=200, help="Stored terms per sequence (default: 200)")
    p_index.add_argument("--max-positions", type=int, default=20, help="Max start positions for grams (default: 20)")
    p_index.add_argument("--limit", type=int, default=None, help="Limit number of sequences (debug/dev)")
    p_index.add_argument("--progress-every", type=int, default=5000, help="Progress print cadence")

    return p


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    p = build_parser()

    # If first arg looks like "fetch"/"index", parse as subcommand.
    # Otherwise treat as probe default.
    if argv and argv[0] in ("fetch", "index"):
        ns = p.parse_args(argv)
        if ns.cmd == "fetch":
            return cmd_fetch(ns)
        if ns.cmd == "index":
            return cmd_index(ns)
        return 1

    # probe
    ns = p.parse_args(argv)
    if not ns.terms:
        p.print_help()
        return 2
    return cmd_probe(ns)


if __name__ == "__main__":
    raise SystemExit(main())
