"""Build a snapshot-based Dryad AI chatbot knowledge JSON from local data/.

Usage (from the repository root):
    python scripts/m2_build_chatbot_knowledge.py

Optional:
    python scripts/m2_build_chatbot_knowledge.py --data-dir data --output data/processed/chatbot/chatbot_knowledge.json

Only Python's standard library is required. This does not call GEE or any API,
run models, or modify the source files. It never includes GeoJSON geometry.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data"
DEFAULT_OUTPUT = DEFAULT_DATA / "processed" / "chatbot" / "chatbot_knowledge.json"


def read_json(data_dir: Path, relative: str):
    with (data_dir / relative).open(encoding="utf-8") as f:
        return json.load(f)


def read_csv(data_dir: Path, relative: str):
    with (data_dir / relative).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def number(value):
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return value
    return int(n) if n.is_integer() else n


def cleaned_csv(rows, numerical=()):
    result = []
    for row in rows:
        result.append({k: (number(v) if k in numerical else v if v != "" else None)
                       for k, v in row.items()})
    return result


def qa(identifier, module, questions, answer, sources):
    return {"id": identifier, "module": module, "questions": questions,
            "answer": answer, "sources": sources}


def build(data_dir: Path):
    # Read only the data needed for grounded answers. No raster or polygon geometry.
    grid = read_json(data_dir, "grid.geojson")
    layer = read_json(data_dir, "processed/vegetation/vegetation.geojson")
    m1 = read_json(data_dir, "processed/m1_model_card.json")
    m1_mortality = read_json(data_dir, "processed/m1_mortality_history.json")
    m1_seasonal = read_json(data_dir, "processed/m1_seasonal_history.json")
    m3 = read_json(data_dir, "processed/m3_model_card.json")
    m3_pointday = read_json(data_dir, "processed/m3_pointday_model_card.json")
    thresholds = cleaned_csv(read_csv(data_dir, "processed/vegetation/anomaly_thresholds.csv"),
                             ("ndvi_threshold", "ndmi_threshold", "calibration_count"))
    static = cleaned_csv(read_csv(data_dir, "processed/patch_static_features.csv"),
                         ("elev_m", "slope_deg", "aspect_deg", "fuel_model"))
    fire_csv = cleaned_csv(read_csv(data_dir, "processed/fires_in_box.csv"),
                           ("year", "acres_in_file", "fire_area_km2", "inside_box_km2", "fire_width_km", "fire_height_km", "share_inside_box"))
    live_sample = read_json(data_dir, "samples/active_fire_goose_2016.geojson")
    v_results = cleaned_csv(read_csv(data_dir, "processed/validation_results.csv"),
                            ("year", "area_km2", "elongation", "baseline", "k0", "k0.5", "k1", "k2", "k3", "k4", "edge_hits"))
    r_scenarios = cleaned_csv(read_csv(data_dir, "eval/routing_eval_20261211T223837Z_scenarios.csv"),
                              ("mean_extra_distance_pct", "mean_risk_reduction_pct"))
    r_search = cleaned_csv(read_csv(data_dir, "eval/routing_eval_20261211T223837Z_search.csv"),
                           ("mean_nodes_expanded",))
    r_weights = cleaned_csv(read_csv(data_dir, "eval/routing_eval_20261211T223837Z_weights.csv"),
                            ("a", "mean_extra_distance_pct", "mean_risk_reduction_pct"))
    risk_fixture = read_json(data_dir, "fixtures/ignition_risk_baseline.json")
    sample_health = read_json(data_dir, "samples/forest_health_sample.geojson")

    assert grid.get("type") == "FeatureCollection"
    assert layer.get("type") == "FeatureCollection"
    original_ids = [f["properties"]["patch_id"] for f in grid["features"]]
    assert len(original_ids) == len(set(original_ids)) == 2061
    by_veg = {f["properties"]["patch_id"]: f["properties"] for f in layer["features"]}
    assert len(by_veg) == len(original_ids) == 2061
    assert set(by_veg) == set(original_ids)
    static_by_id = {r["patch_id"]: r for r in static}
    assert len(static_by_id) == len(original_ids)

    histories = m1_mortality.get("patches", {})
    seasonal = m1_seasonal.get("patches", {})
    assert set(histories) == set(original_ids), "M1 mortality history patch IDs differ"
    assert set(seasonal) == set(original_ids), "M1 seasonal history patch IDs differ"

    patches = {}
    for f in grid["features"]:
        gp = f["properties"]
        pid = gp["patch_id"]
        p = by_veg[pid]
        terrain = static_by_id[pid]
        patches[pid] = {
            "location": {k: gp.get(k) for k in ("row", "col", "center_lon", "center_lat")},
            "vegetation": {
                "class": p.get("vegetation_class"), "code": p.get("vegetation_code"),
                "class_shares": p.get("class_shares"),
                "coverage_fraction": p.get("coverage_fraction"),
                "reference_quality": p.get("vegetation_data_quality"),
                "NDVI": p.get("NDVI"), "NDMI": p.get("NDMI"),
                "ndvi_anomaly": p.get("ndvi_anomaly"),
                "ndmi_anomaly": p.get("ndmi_anomaly"),
                "ndvi_threshold": p.get("ndvi_threshold"),
                "ndmi_threshold": p.get("ndmi_threshold"),
                "ndvi_flag": p.get("ndvi_flag"), "ndmi_flag": p.get("ndmi_flag"),
                "anomaly_detected": p.get("anomaly_detected"),
                "detection_status": p.get("detection_status"),
                "anomaly_eligible": p.get("anomaly_eligible"),
                "anomaly_status_legacy": p.get("anomaly_status"),
                "burn_status": p.get("burn_status"),
                "burn_frac": p.get("burn_frac"), "forest_frac": p.get("forest_frac"),
                "anomaly_quality": p.get("anomaly_data_quality"),
                "satellite_quality": p.get("satellite_data_quality"),
                "obs_count_mean": p.get("obs_count"),
                "measurement_year": p.get("year"),
                "satellite_window": [p.get("window_start"), p.get("window_end")],
                "method": p.get("anomaly_method"),
                "source": "data/processed/vegetation/vegetation.geojson",
            },
            "static_terrain_and_fuel": {
                "elev_m": terrain.get("elev_m"),
                "slope_deg": terrain.get("slope_deg"),
                "aspect_deg": terrain.get("aspect_deg"),
                "fuel_model": terrain.get("fuel_model"),
                "fuel_source": terrain.get("fuel_source"),
                "source": "data/processed/patch_static_features.csv"
            },
            "m1_mortality_history": {
                "years": m1_mortality["years"],
                "likelihood": histories[pid].get("likelihood"),
                "percentile": histories[pid].get("percentile"),
                "source": "data/processed/m1_mortality_history.json"
            },
            "m1_seasonal_health": {
                "values": seasonal[pid],
                "frame_ids": [f["id"] for f in m1_seasonal["frames"]],
                "source": "data/processed/m1_seasonal_history.json"
            }
        }

    veg_counts = Counter(p.get("vegetation_class") for p in by_veg.values())
    status_counts = Counter(p.get("detection_status") for p in by_veg.values())
    burn_counts = Counter(p.get("burn_status") for p in by_veg.values())
    ref_counts = Counter(p.get("vegetation_data_quality") for p in by_veg.values())
    n_evaluated = status_counts.get("not_flagged", 0) + status_counts.get("negative_change_flagged", 0)
    assert sum(status_counts.values()) == 2061
    assert all(not (p.get("anomaly_detected") is True and p.get("detection_status") != "negative_change_flagged") for p in by_veg.values())

    detection_samples = []
    for f in live_sample["features"]:
        p = f.get("properties", {})
        geom = f.get("geometry", {})
        detection_samples.append({
            "patch_id": p.get("patch_id"), "observed_at": p.get("observed_at"),
            "satellite_source": p.get("satellite_source"), "frp_mw": p.get("frp_mw"),
            "confidence": p.get("confidence"),
            "coordinates_lon_lat": (geom.get("coordinates")[:2] if geom.get("type") == "Point" else None),
            "source": "data/samples/active_fire_goose_2016.geojson"
        })

    S_M1 = ["data/processed/m1_model_card.json"]
    S_M2 = ["data/processed/vegetation/vegetation.geojson", "data/processed/vegetation/anomaly_thresholds.csv"]
    S_M3 = ["data/processed/m3_model_card.json", "data/processed/m3_pointday_model_card.json"]
    S_M4 = ["data/processed/fires_in_box.csv", "data/samples/active_fire_goose_2016.geojson"]
    S_ROUTE = ["data/eval/routing_eval_20261211T223837Z_search.csv", "data/eval/routing_eval_20261211T223837Z_scenarios.csv", "data/eval/routing_eval_20261211T223837Z_weights.csv"]

    faq = [
        qa("project_overview", "overview", ["What is Dryad AI?", "What does this application do?", "Explain the Dryad AI project"],
           "Dryad AI combines forest mortality and health information (M1), vegetation and historical anomaly intelligence (M2), ignition-risk information (M3), and fire monitoring, spread and risk-aware routing (M4/routing). The bundled data is a historical/offline snapshot; this JSON does not provide live monitoring.", S_M1+S_M2+S_M3+S_M4+S_ROUTE),
        qa("study_area", "overview", ["What is the study area?", "Where is Dryad AI used?", "Where is Shaver Lake?"],
           "The bundled grid covers the Shaver Lake area in California. It contains 2,061 numbered approximately 500-metre grid patches; the data/grid.geojson file supplies the authoritative patch geometries.", ["data/grid.geojson"]),
        qa("patch_definition", "overview", ["What is a patch?", "What does P_r000_c024 mean?", "What are the patch IDs?"],
           "A patch is a cell in the shared Dryad AI study grid, identified by a stable ID such as P_r000_c024. To ask for an individual patch's vegetation, terrain, historical health, or anomaly status, include its exact patch ID.", ["data/grid.geojson"]),
        qa("data_freshness", "overview", ["Is this live data?", "Do you have real time fire alerts?", "How current is the chatbot knowledge?"],
           "No. This chatbot knowledge file is a snapshot of uploaded repository data, not a live satellite feed, wildfire alert service, forecast, or navigation API. Dates and sources must be checked for live questions.", ["data/processed/vegetation/vegetation.geojson", "data/samples/active_fire_goose_2016.geojson"]),
        qa("m1_method", "forest_health", ["What machine learning model does M1 use?", "How is mortality predicted?", "Which classification algorithm is used for forest mortality?"],
           f"M1's trained mortality model is {m1['algorithm']}. Its target is defined as: {m1['target']} The model card version is {m1['model_version']}.", S_M1),
        qa("m1_training", "forest_health", ["How large is the M1 training dataset?", "What years did M1 train on?", "Where are the training labels from?"],
           f"The M1 model card reports {m1['training']['rows']:,} rows and {m1['training']['positives']:,} positives from {m1['training']['years']}. Labels are based on USFS aerial-survey mortality polygons; the model card states Shaver Lake was not included in training.", S_M1),
        qa("m1_auc", "forest_health", ["How accurate is the mortality model?", "What is M1 ROC AUC?", "How was forest mortality evaluated?"],
           f"M1 reports ROC-AUC {m1['evaluation']['whole_blocks_held_out_out_of_fold_2021_2024']['auc']} from whole-block held-out out-of-fold evaluation, with PR-AUC {m1['evaluation']['whole_blocks_held_out_out_of_fold_2021_2024']['pr_auc']}. These are evaluation metrics, not a guarantee of accuracy for each patch.", S_M1),
        qa("m1_baseline", "forest_health", ["Does adding satellite features beat the baseline?", "Compare M1 against environmental baseline", "How much does M1 improve on its baseline?"],
           "M1's spatial held-out 2021–2023 experiment reports ROC-AUC 0.764 for environment-only vs 0.776 with the additional feature set. But the strict held-out-new-blocks-and-2024 experiment reports 0.718 for environment-only vs 0.683 with the additional feature set. Do not claim satellite features improve every test.", S_M1),
        qa("m1_shaver", "forest_health", ["How did M1 perform at Shaver Lake?", "Unseen-location mortality model AUC", "What is the Shaver Lake model score?"],
           f"The model card reports ROC-AUC {m1['evaluation']['shaver_lake_never_seen_deployed_model']['auc']} and PR-AUC {m1['evaluation']['shaver_lake_never_seen_deployed_model']['pr_auc']} for the deployed model on the Shaver Lake never-seen evaluation set (683 samples). The separate baseline experiment evaluated different configurations and should not be conflated.", S_M1),
        qa("m1_features", "forest_health", ["Which inputs does M1 use?", "What data does mortality prediction use?", "Explain mortality model features"],
           "M1 uses terrain, forest cover, climate, and satellite vegetation features. The stored model card names elevation, slope, aspect, forest fraction, climatic water deficit, drought index, NDVI, NDMI, NBR, within-patch spread, and year-on-year index changes.", S_M1),
        qa("m1_limitations", "forest_health", ["Can M1 confirm tree disease?", "What are the limitations of the mortality model?", "Is forest mortality risk an exact probability?"],
           "No. M1 predicts relative mortality likelihood against aerial-survey-labelled areas, not confirmed disease or absolute regional probability. Unsurveyed patches can be mislabelled as negatives, and performance outside the training geography is uncertain.", S_M1),
        qa("m1_health_index", "forest_health", ["Is health index the same as mortality probability?", "What does the forest health layer show?", "Difference between health index and trained mortality model"],
           "No. The saved sample forest-health layer reports a derived health_index and health_band for selected patches, while M1's model card documents a separately trained mortality classifier. Do not equate the health index with a trained mortality probability.", ["data/samples/forest_health_sample.geojson"]+S_M1),
        qa("m2_classification", "vegetation", ["How do you classify vegetation?", "What does LANDFIRE mean in Dryad?", "Are vegetation classes AI predictions?"],
           "M2's vegetation classes are reference lookups from LANDFIRE LF2024 EVT, not predictions from a learned vegetation classifier. Each patch has a dominant reference class when enough raster coverage is available.", S_M2),
        qa("m2_counts", "vegetation", ["How many patches are there?", "How many vegetation grid cells?", "How large is the vegetation dataset?"],
           f"The bundled vegetation layer has {len(by_veg):,} patches, including {ref_counts.get('missing',0)} without LANDFIRE class coverage.", S_M2),
        qa("m2_major_class", "vegetation", ["Which vegetation type is most common?", "What is the dominant vegetation class?", "What vegetation dominates Shaver Lake?"],
           f"The most frequent dominant patch class is {veg_counts.most_common(1)[0][0]} ({veg_counts.most_common(1)[0][1]} patches) in the bundled LANDFIRE reference lookup.", S_M2),
        qa("ndvi", "vegetation", ["What is NDVI?", "What does the greenness index mean?", "Explain NDVI satellite index"],
           "NDVI is the normalized difference vegetation index, computed from near-infrared and red satellite bands. Dryad uses NDVI as a relative greenness measurement; a single NDVI value does not diagnose forest health or disease.", ["data/processed/vegetation/vegetation.geojson"]),
        qa("ndmi", "vegetation", ["What is NDMI?", "How do you measure canopy moisture?", "Explain NDMI"],
           "NDMI is the normalized difference moisture index, computed using near-infrared and shortwave-infrared satellite bands. Dryad uses it as an indicator of vegetation moisture, not a direct sensor of absolute water content.", ["data/processed/vegetation/vegetation.geojson"]),
        qa("m2_satellite", "vegetation", ["What satellite data supports M2?", "Where do NDVI and NDMI come from?", "When were the vegetation measurements collected?"],
           "M2's bundled per-patch vegetation measurements come from Sentinel-2 SR Harmonized and are labeled as a June 1 to August 31, 2026 extraction. This is stored data, not fresh data fetched by the chatbot.", S_M2),
        qa("m2_anomaly", "vegetation", ["How are vegetation anomalies detected?", "What is the anomaly detection method?", "Does M2 use a pretrained model?"],
           "M2 uses statistical, vegetation-class-specific thresholds based on historical NDVI and NDMI anomalies, rather than a pretrained anomaly model. Its saved method identifier is historical_class_lower_5pct_v0. A negative-change flag means an unusually negative index change, not confirmed damage or disease.", S_M2),
        qa("m2_anomaly_counts", "vegetation", ["How many patches are anomalous?", "How many negative changes were flagged?", "How many patches were not evaluated?"],
           f"The bundled 2026 detector flagged {status_counts.get('negative_change_flagged',0)} patches, did not flag {status_counts.get('not_flagged',0)}, and did not evaluate {status_counts.get('not_evaluated',0)}. Of {n_evaluated} evaluated patches, {round(status_counts.get('negative_change_flagged',0)/n_evaluated*100,1) if n_evaluated else 0}% were flagged. This is not an accuracy statistic.", S_M2),
        qa("m2_eligible", "vegetation", ["Why wasn't a patch evaluated for anomaly?", "What does not evaluated mean?", "Why are anomaly results null?"],
           "A patch may be not evaluated because of burn exclusions, insufficient forest cover, missing data, or no sufficiently populated vegetation-class peer group/threshold. The final field is detection_status; the legacy anomaly_status field describes preprocessing/eligibility and can say 'not_evaluated' even when detection_status is 'negative_change_flagged'.", S_M2),
        qa("m2_burn", "vegetation", ["How many patches are burned?", "What do burn status categories mean?", "How does burn affect anomaly detection?"],
           f"The bundled layer categorizes {burn_counts.get('unburned',0)} patches as unburned, {burn_counts.get('partial',0)} as partial, and {burn_counts.get('mostly_burned',0)} as mostly burned. Burn-affected patches are typically excluded from the current statistical anomaly detector.", S_M2),
        qa("m2_accuracy", "vegetation", ["What is the accuracy of M2 anomaly detector?", "Are the 93 anomaly flags real damage?", "How is anomaly detection validated?"],
           "The count of negative-change flags is a detection count, not validated classification accuracy. The bundled data does not include independent damage/disease labels for M2 anomaly flags, and historical burn masks may use retrospective information. Do not claim precision or recall for M2 anomalies.", S_M2),
        qa("m3_overview", "ignition_risk", ["What is ignition risk?", "How does Dryad estimate fire ignition risk?", "Explain M3 fire risk"],
           "M3's saved model cards describe fire ignition risk experiments using weather, dry conditions, terrain and fuel data. Both included model cards say 'rule-based index, not trained' in their verdict. Do not describe the deployed index as a validated trained probability model.", S_M3),
        qa("m3_inputs", "ignition_risk", ["What inputs affect ignition risk?", "Does wind affect fire ignition?", "Does Dryad use humidity and fuel for ignition risk?"],
           "The M3 candidate feature sets include wind speed, gusts, temperature, relative humidity, precipitation, vapor-pressure deficit, terrain elevation/slope and fuel-type shares.", S_M3),
        qa("m3_experiments", "ignition_risk", ["What ML algorithms did M3 try?", "How is ignition model evaluated?", "Does M3 use logistic regression?"],
           "The bundled M3 cards report candidate logistic regression and histogram-gradient-boosting experiments against VPD-only/seasonal baselines, evaluated with PR-AUC and calibration checks. The saved final verdict remains a rule-based index rather than a trained deployed model.", S_M3),
        qa("m3_limitations", "ignition_risk", ["Is the ignition risk a fire warning?", "How accurate is the ignition forecast?", "Can fire ignition risk be trusted as a probability?"],
           "No. M3's saved model card warns its relative index is not a calibrated probability or warning. Input satellite detections can include false alarms or prescribed burns; historical reanalysis weather differs from forecast weather.", S_M3),
        qa("m3_offline", "ignition_risk", ["Do you have current ignition weather?", "Is the ignition weather data live?", "What is the weather fixture?"],
           "The bundled ignition weather fixture is explicitly an illustrative offline August 2026 baseline, not a live forecast. The chatbot cannot provide current conditions from this JSON.", ["data/fixtures/ignition_risk_baseline.json"]),
        qa("m4_fires", "fire_monitoring", ["What fires are in the dataset?", "What historical wildfire records exist?", "How many historical fire records are bundled?"],
           f"The bundled data includes {len(fire_csv)} rows in a historical fires-in-box table and {len(detection_samples)} detections in the Goose 2016 active-fire *sample* GeoJSON. These are historical records and offline demonstrations, not currently active fires.", S_M4),
        qa("m4_firms", "fire_monitoring", ["What is FIRMS?", "How are active fires detected?", "What does VIIRS mean in fire monitoring?"],
           "The bundled fire-monitoring sample contains VIIRS satellite fire detections with observation timestamps, sources, and fire radiative power (FRP). A detection is evidence of a satellite observation; it is not an independently confirmed ongoing fire.", ["data/samples/active_fire_goose_2016.geojson"]),
        qa("m4_goose", "fire_monitoring", ["What is the Goose 2016 example?", "Which fire is used for validation?", "Tell me about Goose fire data"],
           f"The bundled Goose 2016 example includes {len(detection_samples)} point observations and a historical fire perimeter. It is a demonstration/validation dataset, not live active-fire data.", ["data/samples/active_fire_goose_2016.geojson", "data/processed/goose_2016_perimeter.geojson"]),
        qa("m4_spread", "fire_monitoring", ["Does Dryad predict fire spread?", "How is fire spread simulated?", "Can a fire spread simulation be taken as fact?"],
           "The dataset includes historical fire-spread validation cases and simulated-versus-reference comparisons. Fire spread output is a model simulation with uncertainty, not a confirmed future fire perimeter. The CSV files contain several variants and split labels (tune/test).", ["data/processed/validation_results.csv"]),
        qa("m4_limitations", "fire_monitoring", ["Can I use the fire map to evacuate?", "Are satellite detections always accurate?", "Is a fire perimeter prediction guaranteed?"],
           "No. Historical satellite samples and simulated spread are not official emergency alerts, evacuation routes, or ground-confirmed wildfire perimeters. For an actual fire, use official emergency management information.", S_M4),
        qa("routing_approach", "routing", ["What routing algorithm does Dryad use?", "Does the project use A star?", "How does risk aware routing work?"],
           "The bundled routing evaluation compares A* and Dijkstra search algorithms, and studies a tradeoff between route distance and a risk cost. The JSON snapshot contains evaluation data, not a live route planner.", S_ROUTE),
        qa("routing_search", "routing", ["Is A star faster than Dijkstra?", "How many nodes did routing search expand?", "Compare A* to Dijkstra routing"],
           f"In the bundled routing experiment, A* expanded a mean of {r_search[0]['mean_nodes_expanded']} nodes and Dijkstra a mean of {r_search[1]['mean_nodes_expanded']} nodes. This is an experiment-specific comparison, not a general runtime guarantee.", ["data/eval/routing_eval_20261211T223837Z_search.csv"]),
        qa("routing_weights", "routing", ["What is the routing distance-risk tradeoff?", "How does risk weight affect routing?", "Does safer routing take longer?"],
           "The bundled routing weight sweep reports progressively larger mean extra distance and greater mean risk reduction as the risk weight increases. For weight 12, it reports 9.93% extra distance and 2.34% risk reduction. These are experiment averages, not individual route guarantees.", ["data/eval/routing_eval_20261211T223837Z_weights.csv"]),
        qa("routing_weather", "routing", ["Does wind affect routes?", "How are hotter and windier routing scenarios compared?", "Can safer routes change with weather?"],
           "The bundled routing scenarios compare baseline, warmer, windier, and hot-windy-drier conditions. These are scenario evaluations rather than observed live route changes; the exact results are in routing_evaluation.scenarios.", ["data/eval/routing_eval_20261211T223837Z_scenarios.csv"]),
        qa("routing_live", "routing", ["Can you give me a live evacuation route?", "What is the safest road right now?", "Navigate me away from a fire"],
           "This JSON is not connected to live fire, road closure or traffic data. The chatbot must not invent safe routes or use offline routing experiment averages for emergency navigation.", S_ROUTE),
    ]

    source_paths = [
        "grid.geojson", "processed/vegetation/vegetation.geojson",
        "processed/vegetation/anomaly_thresholds.csv", "processed/patch_static_features.csv",
        "processed/m1_model_card.json", "processed/m1_mortality_history.json",
        "processed/m1_seasonal_history.json", "processed/m3_model_card.json",
        "processed/m3_pointday_model_card.json", "processed/fires_in_box.csv",
        "samples/active_fire_goose_2016.geojson", "processed/validation_results.csv",
        "eval/routing_eval_20261211T223837Z_scenarios.csv",
        "eval/routing_eval_20261211T223837Z_search.csv",
        "eval/routing_eval_20261211T223837Z_weights.csv",
        "fixtures/ignition_risk_baseline.json", "samples/forest_health_sample.geojson",
        "processed/goose_2016_perimeter.geojson",
    ]
    source_inventory = []
    for path in source_paths:
        raw = (data_dir / path).read_bytes()
        source_inventory.append({"path": "data/" + path, "bytes": len(raw),
                                 "sha256": hashlib.sha256(raw).hexdigest()})

    status_dict = dict(status_counts)
    obj = {
        "schema_version": "1.0.0",
        "snapshot_generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot_type": "offline_repository_data_only",
        "project": {
            "name": "Dryad AI", "study_area": "Shaver Lake, California, USA",
            "study_area_bbox_wgs84": [-119.50, 37.00, -119.25, 37.20],
            "grid_patch_count": len(original_ids), "modules": [
                {"id": "M1", "name": "Forest health and mortality prediction"},
                {"id": "M2", "name": "Vegetation and anomaly intelligence"},
                {"id": "M3", "name": "Ignition risk and weather"},
                {"id": "M4", "name": "Fire monitoring and spread"},
                {"id": "routing", "name": "Risk-aware routing"},
            ],
        },
        "use_and_safety": {
            "not_live": True, "no_chatbot_can_verify_current_fire_or_weather": True,
            "avoid_confirmed_disease_claims": True,
            "avoid_emergency_navigation_advice": True,
            "do_not_invent_missing_data": True,
            "patch_lookup_instruction": "Extract an exact patch ID matching P_r###_c###, then look up patches[patch_id]; do not choose a similar ID.",
            "faq_matching_instruction": "Use N-gram matching for FAQ intent retrieval. Do not N-gram-index every numeric field or every patch record; resolve patch IDs by exact lookup.",
            "source_footnote_instruction": "Cite the relative data source path alongside a factual answer.",
            "limitations": [
                "Snapshot not live: no current fire, weather, road, or evacuation updates.",
                "M2 anomaly flags are statistical changes, not validated tree disease labels.",
                "M3 bundled model-card verdicts both say rule-based index, not trained.",
                "Several evaluation results were obtained on held-out experiments and may not generalize.",
                "M1 mortality likelihood is relative to surveyed training data, not an absolute real-world mortality probability.",
            ]
        },
        "summary": {
            "patch_count": len(original_ids),
            "vegetation_class_counts": {k if k is not None else "__missing__": v for k, v in veg_counts.most_common()},
            "distinct_named_dominant_vegetation_classes": len([k for k in veg_counts if k is not None]),
            "vegetation_reference_quality_counts": dict(ref_counts),
            "burn_status_counts": dict(burn_counts),
            "anomaly_detection_status_counts": status_dict,
            "anomaly_evaluated_count": n_evaluated,
            "anomaly_flag_rate_among_evaluated_pct": round(status_counts.get("negative_change_flagged", 0) / n_evaluated * 100, 2) if n_evaluated else None,
            "historical_fires_in_box_rows": len(fire_csv),
            "goose_2016_viirs_sample_points": len(detection_samples),
            "m1_mortality_history_years": m1_mortality["years"],
            "m1_seasonal_frames": m1_seasonal["frames"],
        },
        "model_cards": {
            "m1_forest_mortality": {"source": "data/processed/m1_model_card.json", "data": m1},
            "m3_ignition_risk_candidate": {"source": "data/processed/m3_model_card.json", "data": m3},
            "m3_point_day_candidate": {"source": "data/processed/m3_pointday_model_card.json", "data": m3_pointday},
        },
        "vegetation_thresholds": {
            "method": "historical_class_lower_5pct_v0",
            "source": "data/processed/vegetation/anomaly_thresholds.csv",
            "entries": thresholds,
        },
        "routing_evaluation": {
            "not_live_routes": True,
            "scenarios": r_scenarios,
            "search_comparison": r_search,
            "weight_sweep": r_weights,
            "source_files": S_ROUTE,
        },
        "fire_monitoring": {
            "historical_fires_in_box": {"rows": fire_csv, "source": "data/processed/fires_in_box.csv", "not_live": True},
            "historical_goose_2016_viirs_samples": {"observations": detection_samples, "not_live": True},
            "spread_validation_cases": {"rows": v_results, "source": "data/processed/validation_results.csv", "not_forecast": True},
        },
        "ignition_risk": {
            "weather_fixture": risk_fixture,
            "source": "data/fixtures/ignition_risk_baseline.json",
            "note": "Illustrative offline weather fixture, not a live forecast."
        },
        "forest_health_sample": {
            "patches": [f.get("properties", {}) for f in sample_health.get("features", [])],
            "source": "data/samples/forest_health_sample.geojson",
            "note": "Only three fixture/sample patches; not a full live health index layer."
        },
        "faq_entries": faq,
        "patches": patches,
        "source_inventory": source_inventory,
    }
    # Basic cross-file and privacy checks.
    assert len(obj["patches"]) == 2061
    assert len(obj["faq_entries"]) >= 30
    assert "coordinates" not in str(obj["patches"][original_ids[0]]).split("static_terrain_and_fuel")[0]  # no polygons
    return obj


def main():
    parser = argparse.ArgumentParser(description="Build the Dryad AI chatbot knowledge snapshot")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()
    if not data_dir.is_dir():
        parser.error(f"Data folder not found: {data_dir}")
    knowledge = build(data_dir)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as f:
        json.dump(knowledge, f, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    again = json.loads(output.read_text(encoding="utf-8"))
    assert len(again["patches"]) == 2061
    print("Knowledge file:", output)
    print("Size (MB):", round(output.stat().st_size / 1e6, 2))
    print("Patch records:", len(again["patches"]))
    print("FAQ entries:", len(again["faq_entries"]))
    print("Modules:", ", ".join(m["id"] for m in again["project"]["modules"]))
    print("Detector statuses:", again["summary"]["anomaly_detection_status_counts"])
    print("Validation PASSED")


if __name__ == "__main__":
    main()
