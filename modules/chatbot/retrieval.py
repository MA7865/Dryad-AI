"""Small, local retrieval helpers for the existing chatbot snapshot."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "processed" / "chatbot" / "chatbot_knowledge.json"
PATCH_RE = re.compile(r"\bP_r\d{3}_c\d{3}\b", re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-z0-9]+")
STOP = {"the", "what", "does", "how", "is", "are", "a", "an", "of", "in", "for", "to", "and", "do", "this", "that", "with", "about", "it", "work", "use", "dryad"}

@lru_cache(maxsize=1)
def load_knowledge(path: str | Path = DATA_PATH) -> dict:
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def tokens(text: str) -> set[str]:
    return {word for word in TOKEN_RE.findall(text.lower()) if word not in STOP and len(word) > 1}


def retrieve(question: str, knowledge: dict | None = None) -> dict:
    data = knowledge or load_knowledge()
    patch_ids = PATCH_RE.findall(question)
    if patch_ids:
        raw_id = patch_ids[0]
        patch_id = f"P_r{raw_id[3:6]}_c{raw_id[-3:]}"
        record = data.get("patches", {}).get(patch_id)
        if record is None:
            return {"kind": "missing_patch", "patch_id": patch_id, "evidence": None, "sources": ["data/processed/chatbot/chatbot_knowledge.json"]}
        return {"kind": "patch", "patch_id": patch_id, "evidence": {"patch_id": patch_id, "record": record},
                "sources": sorted({v.get("source") for v in record.values() if isinstance(v, dict) and v.get("source")})}

    query = tokens(question)
    ranked = []
    for faq in data.get("faq_entries", []):
        candidates = [" ".join(faq.get("questions", [])), faq.get("answer", ""), faq.get("module", "")]
        words = tokens(" ".join(candidates))
        overlap = len(query & words)
        if overlap:
            ranked.append((overlap / max(1, len(query)), overlap, faq))
    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    if not ranked or ranked[0][1] < 1:
        return {"kind": "unsupported", "evidence": None, "sources": []}
    selected = [row[2] for row in ranked[:3] if row[1] >= ranked[0][1] - 1]

    # Attach compact canonical sections for questions needing underlying metrics/data.
    q = question.lower()
    extra = {}
    section_map = {
        "model_cards": ("metric", "model", "mortality", "auc", "m1", "classifier", "ignition"),
        "ignition_risk": ("weather", "ignition", "risk", "m3"),
        "routing_evaluation": ("route", "routing", "dijkstra", "astar", "a*", "risk-aware"),
        "fire_monitoring": ("fire", "spread", "monitoring", "perimeter", "firms", "m4"),
        "summary": ("summary", "how many", "count", "dataset", "patches", "anomaly"),
        "vegetation_thresholds": ("threshold", "anomaly", "ndvi", "ndmi", "vegetation"),
        "forest_health_sample": ("health layer", "health index", "sample patch"),
    }
    for section, terms in section_map.items():
        if any(term in q for term in terms):
            extra[section] = data.get(section)
    evidence = {"faq_entries": selected, **extra}
    sources = sorted({source for faq in selected for source in faq.get("sources", [])})
    sources += sorted({data[section]["source"] for section in extra if section in ("vegetation_thresholds", "forest_health_sample") and data.get(section, {}).get("source")})
    return {"kind": "faq", "evidence": evidence, "sources": list(dict.fromkeys(sources))}
