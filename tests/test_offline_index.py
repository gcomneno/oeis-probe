from __future__ import annotations

from pathlib import Path

from oeis_probe.offline_index import build_offline_index, search_offline_index


def test_offline_index_build_and_search(tmp_path: Path) -> None:
    # Minimal stripped-like content:
    # A000045 Fibonacci: 0,1,1,2,3,5,8,13,21,34,55,89
    # A000040 primes:   2,3,5,7,11,13,17,19
    stripped = tmp_path / "stripped"
    stripped.write_text(
        "\n".join(
            [
                "A000045 ,0,1,1,2,3,5,8,13,21,34,55,89,144,233,377",
                "A000040 ,2,3,5,7,11,13,17,19,23,29,31",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    db = tmp_path / "oeis_index.sqlite"
    build_offline_index(
        stripped_path=stripped,
        index_db=db,
        k=6,
        max_terms=50,
        max_positions=10,
        limit=None,
        progress_every=0,
    )

    # Search Fibonacci prefix
    hits = search_offline_index([0, 1, 1, 2, 3, 5, 8, 13], db, max_hits=5, rank="prefer-early")
    assert hits, "expected hits"
    assert hits[0].a_number == "A000045"
    assert hits[0].match_len >= 8

    # Search primes
    hits2 = search_offline_index([2, 3, 5, 7, 11, 13], db, max_hits=5, rank="prefer-early")
    assert hits2 and hits2[0].a_number == "A000040"
