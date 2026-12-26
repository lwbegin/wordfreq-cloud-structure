#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for wordfreq-cloud-structure."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def die(message: str, code: int = 1) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


def load_config(path: str | Path) -> tuple[dict[str, Any], Path]:
    cfg_path = Path(path).expanduser().resolve()
    if not cfg_path.is_file():
        die(f"config file not found: {cfg_path}")
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in config {cfg_path}: {exc}")
    validate_config(cfg)
    return cfg, cfg_path.parent


def validate_config(cfg: dict[str, Any]) -> None:
    articles = cfg.get("articles")
    if not isinstance(articles, list) or len(articles) != 2:
        die("config.articles must contain exactly two article objects")
    ids = []
    for idx, art in enumerate(articles):
        if not isinstance(art, dict):
            die(f"config.articles[{idx}] must be an object")
        for key in ("id", "file", "title"):
            if not art.get(key):
                die(f"config.articles[{idx}].{key} is required")
        ids.append(str(art["id"]))
    if len(set(ids)) != 2:
        die("the two article ids must be different")
    if not cfg.get("output_dir"):
        die("config.output_dir is required")


def resolve_path(base: Path, value: str | Path) -> Path:
    p = Path(value).expanduser()
    if not p.is_absolute():
        p = base / p
    return p.resolve()


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path) -> Any:
    if not path.is_file():
        die(f"file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in {path}: {exc}")


def count_independent_occurrences(text: str, literal_to_final: dict[str, str]) -> dict[str, int]:
    """Longest-match-first occurrence counting over literal candidates.

    For every contiguous CJK/alnum segment of `text`, scan left to right and, at
    each position, match the longest candidate literal. A hit consumes its whole
    span, so a shorter term nested inside a longer kept term is not counted there
    (it keeps only its genuinely independent occurrences). Returns counts keyed
    by the final display word each literal maps to.
    """
    import re
    from collections import defaultdict

    normalized = re.sub(r"\s+", "", str(text or ""))
    segments = re.split(r"[^\u4e00-\u9fffA-Za-z0-9]+", normalized)
    by_len: dict[int, dict[str, str]] = {}
    for literal, final in literal_to_final.items():
        literal = str(literal or "").strip()
        if literal:
            by_len.setdefault(len(literal), {})[literal] = final
    if not by_len:
        return {}
    lengths = sorted(by_len.keys(), reverse=True)
    counts: dict[str, int] = defaultdict(int)
    for seg in segments:
        if not seg:
            continue
        n = len(seg)
        i = 0
        while i < n:
            hit = False
            for L in lengths:
                if i + L > n:
                    continue
                cand = seg[i:i + L]
                bucket = by_len.get(L)
                if cand in bucket:
                    counts[bucket[cand]] += 1
                    i += L
                    hit = True
                    break
            if not hit:
                i += 1
    return dict(counts)


def article_pair(cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    return cfg["articles"][0], cfg["articles"][1]


def output_dir(cfg: dict[str, Any], base: Path) -> Path:
    out = resolve_path(base, cfg["output_dir"])
    out.mkdir(parents=True, exist_ok=True)
    return out