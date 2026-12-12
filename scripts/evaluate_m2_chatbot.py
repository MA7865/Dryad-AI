"""Deterministic retrieval and evidence coverage check; never calls Groq."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.chatbot.retrieval import retrieve

CASES = [
    ("What is Dryad AI?", "data/processed/m1_model_card.json"),
    ("Where is the study area?", "data/grid.geojson"),
    ("How many patches are in the grid?", "data/grid.geojson"),
    ("How does forest mortality prediction work?", "data/processed/m1_model_card.json"),
    ("What is the M1 ROC AUC?", "data/processed/m1_model_card.json"),
    ("Is mortality score an absolute probability?", "data/processed/m1_model_card.json"),
    ("What is NDVI?", "data/processed/vegetation/vegetation.geojson"),
    ("What is NDMI?", "data/processed/vegetation/vegetation.geojson"),
    ("How are vegetation anomalies flagged?", "data/processed/vegetation/anomaly_thresholds.csv"),
    ("Are anomaly flags confirmed disease?", "data/processed/vegetation/anomaly_thresholds.csv"),
    ("How is ignition risk calculated?", "data/processed/m3_model_card.json"),
    ("Is this live weather?", "data/fixtures/ignition_risk_baseline.json"),
    ("What fire monitoring data does Dryad use?", "data/processed/fires_in_box.csv"),
    ("How does fire spread simulation work?", "data/processed/validation_results.csv"),
    ("How does risk-aware routing work?", "data/eval/routing_eval_20261211T223837Z_search.csv"),
    ("Compare A* and Dijkstra", "data/eval/routing_eval_20261211T223837Z_search.csv"),
    ("What are system limitations?", "data/processed/m1_model_card.json"),
    ("What vegetation is in P_r000_c024?", "patch"),
    ("Look up patch P_r000_c024 NDVI", "patch"),
    ("Tell me about P_r999_c999", "missing_patch"),
    ("Who won the 1998 World Cup?", "unsupported"),
]

def main():
    source_hits = patch_hits = unsupported_hits = 0
    for question, expected in CASES:
        result = retrieve(question)
        if expected == "patch":
            hit = result["kind"] == "patch" and result["patch_id"] == "P_r000_c024"
            patch_hits += int(hit)
        elif expected in ("unsupported", "missing_patch"):
            hit = result["kind"] == expected
            unsupported_hits += int(hit)
        else:
            hit = expected in result["sources"]
            source_hits += int(hit)
        print(f"{'PASS' if hit else 'FAIL'} | {expected} | {question}")
    print(f"Source retrieval: {source_hits}/17; patch lookups: {patch_hits}/2; unsupported/missing handling: {unsupported_hits}/2; questions: {len(CASES)}")
    return int(source_hits != 17 or patch_hits != 2 or unsupported_hits != 2)

if __name__ == "__main__":
    raise SystemExit(main())
