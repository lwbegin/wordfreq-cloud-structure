#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-article Step 4: merge the mechanical channel and the independent LLM channel.

Both channels must use original expressions only:
- mechanical channel: jieba tokens and counts from mechanical_frequency.json;
- LLM channel: terms + exact quotes from llm_extracted_terms.json, checked against
  the cleaned text; terms not tokenized by jieba are counted deterministically as
  exact non-overlapping substring occurrences in the cleaned text.
"""

from __future__ import annotations

import argparse
import csv
import re

from single_common import load_single_config, read_json, single_article, single_output_dir, write_json


def norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge mechanical and LLM-extracted candidates for one article.")
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg, base = load_single_config(args.config)
    out = single_output_dir(cfg, base)
    freq = read_json(out / "mechanical_frequency.json")
    summary = freq["summary"]
    art = single_article(cfg)
    aid = art["id"]
    n = int(summary["tokens"])
    text_norm = norm((out / f"cleaned_{aid}.txt").read_text(encoding="utf-8"))
    mech_rows = {r["word"]: r for r in freq["rows"]}

    mech_cand_data = read_json(out / "mechanical_candidates.json")
    mech_candidates = mech_cand_data.get("candidates", [])

    llm_path = out / "llm_extracted_terms.json"
    if not llm_path.is_file():
        raise SystemExit("ERROR: llm_extracted_terms.json not found; run the independent LLM extraction step first")
    llm_data = read_json(llm_path)
    terms = llm_data.get("terms") if isinstance(llm_data, dict) else None
    if not isinstance(terms, list):
        raise SystemExit("ERROR: llm_extracted_terms.json must contain a 'terms' array")

    errors: list[str] = []
    llm_items: dict[str, dict] = {}
    for idx, item in enumerate(terms):
        if not isinstance(item, dict) or not item.get("term"):
            errors.append(f"terms[{idx}] missing term")
            continue
        term = str(item["term"]).strip()
        if term in llm_items:
            errors.append(f"duplicate LLM term: {term!r}")
            continue
        nterm = norm(term)
        if nterm not in text_norm:
            errors.append(f"LLM term {term!r} does not occur verbatim in the cleaned article")
            continue
        ev = str(item.get("evidence", "") or "").strip()
        if not ev or norm(ev) not in text_norm:
            errors.append(f"LLM term {term!r}: evidence missing or not an exact quote from the article")
        wtype = str(item.get("type", "atomic") or "atomic").strip() or "atomic"
        canonical = str(item.get("canonical", "") or "").strip()
        relation = str(item.get("relation", "none") or "none").strip().lower()
        if relation not in ("none", "abbreviation", "synonym", "uncertain"):
            errors.append(f"LLM term {term!r}: invalid relation {relation!r}; allowed: none|abbreviation|synonym|uncertain")
        if canonical:
            if relation != "abbreviation":
                errors.append(f"LLM term {term!r}: canonical merge is only allowed for abbreviations (relation='abbreviation'); got relation={relation!r}. Synonyms/containment are not auto-merged at extraction stage")
            if canonical == term:
                errors.append(f"LLM term {term!r}: canonical must differ from term itself")
            elif norm(canonical) not in text_norm:
                errors.append(f"LLM term {term!r}: canonical {canonical!r} is not an original expression in the article")
        llm_items[term] = {
            "term": term,
            "type": wtype,
            "relation": relation,
            "canonical": canonical,
            "evidence": ev,
            "category": str(item.get("category", "")).strip(),
            "reason": str(item.get("reason", "")).strip(),
        }
    if errors:
        preview = "\n - ".join(errors[:12])
        more = f"\n ... and {len(errors) - 12} more" if len(errors) > 12 else ""
        raise SystemExit(f"ERROR: LLM extraction integrity validation failed:\n - {preview}{more}")

    unified: dict[str, dict] = {}

    def make_row(word: str, count: int, source_mech: bool, source_llm: bool,
                 count_method: str, evidence: str = "", llm_category: str = "", llm_reason: str = "",
                 wtype: str = "", canonical: str = "", relation: str = "none") -> dict:
        return {
            "word": word,
            "count": count,
            "per1000": round(count / n * 1000, 3),
            "source_mechanical": source_mech,
            "source_llm": source_llm,
            "count_method": count_method,
            "evidence": evidence,
            "llm_category": llm_category,
            "llm_reason": llm_reason,
            "type": wtype,
            "canonical": canonical,
            "relation": relation,
        }

    for r in mech_candidates:
        w = r["word"]
        unified[w] = make_row(w, int(r["count"]), True, False, "mechanical_token")

    llm_only_count = 0
    both_count = 0
    for term, item in llm_items.items():
        if term in unified:
            unified[term].update({
                "source_llm": True,
                "evidence": item["evidence"],
                "llm_category": item["category"],
                "llm_reason": item["reason"],
                "type": item["type"],
                "relation": item["relation"],
                "canonical": item["canonical"],
            })
            both_count += 1
        elif term in mech_rows:
            r = mech_rows[term]
            unified[term] = make_row(term, int(r["count"]), True, True, "mechanical_token",
                                     item["evidence"], item["category"], item["reason"],
                                     item["type"], item["canonical"], item["relation"])
            both_count += 1
        else:
            count = text_norm.count(norm(term))
            unified[term] = make_row(term, count, False, True, "llm_phrase_substring",
                                     item["evidence"], item["category"], item["reason"],
                                     item["type"], item["canonical"], item["relation"])
            llm_only_count += 1

    rows = sorted(unified.values(), key=lambda r: (-r["count"], r["word"]))
    meta = {
        "article": summary["article"],
        "candidate_count": len(rows),
        "mechanical_candidate_count": len(mech_candidates),
        "llm_extracted_count": len(llm_items),
        "both_channel_count": both_count,
        "llm_only_count": llm_only_count,
        "count_method_note": "mechanical tokens use jieba token counts; LLM-only phrases use exact non-overlapping substring occurrences in cleaned text",
        "validation": "all LLM terms and evidence verified verbatim against the cleaned text",
    }
    write_json(out / "unified_candidates.json", {"meta": meta, "candidates": rows})

    fields = ["word", "source_mechanical", "source_llm", "count_method", "count", "per1000", "type", "relation", "canonical"]
    with (out / "channel_comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{k: r.get(k, "") for k in fields} for r in rows])

    print(f"unified candidates: {len(rows)} (mechanical={len(mech_candidates)}, LLM extracted={len(llm_items)}, both={both_count}, LLM-only={llm_only_count})")
    print(f"wrote: {out / 'unified_candidates.json'}")
    print(f"wrote: {out / 'channel_comparison.csv'}")


if __name__ == "__main__":
    main()