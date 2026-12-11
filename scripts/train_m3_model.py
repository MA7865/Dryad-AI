"""M3 step 3: train, compare with the VPD-only rule, apply the pass/fail rule.

Run after m3_build_training_table:  python -m scripts.train_m3_model
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from scripts.m3_bootstrap import episode_bootstrap_indices

TABLE = "data/training/m3_training_table.csv"
MODEL_OUT = "data/processed/m3_model.joblib"
CARD_OUT = "data/processed/m3_model_card.json"
BASE_FEATURES = [
    "vpd_kpa", "temp_c", "rh_pct", "wind_speed_ms", "wind_gust_ms",
    "precip_prev_1d", "precip_prev_7d", "precip_prev_30d",
    "elev_m", "slope_deg", "aspect_sin", "aspect_cos", "burnable_frac",
]
N_BOOT = 300
SEED = 20261129
MIN_REL_GAIN = 0.10        # trained model must beat VPD-only by 10% (relative PR-AUC)
CAL_RATIO = (0.5, 2.0)     # mean predicted / observed rate must be within this range
CAL_MIN_SPEARMAN = 0.8     # and predictions must rank the 10 score bins in the right order


def wap(y, s, w) -> float:
    return float(average_precision_score(y, s, sample_weight=w))


def best_threshold(y, s, w) -> float:
    p, r, t = precision_recall_curve(y, s, sample_weight=w)
    f1 = 2 * p[:-1] * r[:-1] / np.maximum(p[:-1] + r[:-1], 1e-12)
    return float(t[int(np.argmax(f1))])


def at_threshold(y, s, w, t) -> dict:
    hit = s >= t
    tp = w[hit & y].sum()
    return {"precision": float(tp / max(w[hit].sum(), 1e-12)),
            "recall": float(tp / max(w[y].sum(), 1e-12))}


def calibration(y, s, w, bins: int = 10) -> pd.DataFrame:
    b = pd.qcut(pd.Series(s).rank(method="first"), bins, labels=False)
    df = pd.DataFrame({"b": b, "ws": w * s, "wy": w * y.astype(float), "w": w})
    g = df.groupby("b").sum()
    return pd.DataFrame({"predicted": g["ws"] / g["w"], "observed": g["wy"] / g["w"]})


def load():
    t = pd.read_csv(TABLE, parse_dates=["date"])
    dummies = pd.get_dummies(t["fuel_group"], prefix="fuel", dtype=float)
    return pd.concat([t, dummies], axis=1), BASE_FEATURES + list(dummies.columns)


def main() -> None:
    table, features = load()
    parts = {s: table[table["split"] == s].reset_index(drop=True)
             for s in ("train", "validation", "test")}
    tr, va, te = parts["train"], parts["validation"], parts["test"]
    counts = {}
    for name, d in parts.items():
        counts[name] = {"positives": int(d["positive"].sum()),
                        "episodes": int(d["episode_id"].nunique()), "rows": int(len(d))}
        print(f"{name}: {counts[name]['positives']} positives from "
              f"{counts[name]['episodes']} fires, {counts[name]['rows']} rows")

    ytr = tr["positive"].astype(int).to_numpy()
    wtr = tr["weight"].to_numpy(float)
    wtr = wtr * len(wtr) / wtr.sum()   # same ranking, friendlier numbers for the fitters
    models = {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000)),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=200, max_leaf_nodes=15,
            min_samples_leaf=200, l2_regularization=1.0, random_state=0),
    }
    models["logistic"].fit(tr[features], ytr, logisticregression__sample_weight=wtr)
    models["hist_gradient_boosting"].fit(tr[features], ytr, sample_weight=wtr)

    yva = va["positive"].to_numpy(bool)
    wva = va["weight"].to_numpy(float)
    sva = {n: m.predict_proba(va[features])[:, 1] for n, m in models.items()}
    val_ap = {n: wap(yva, s, wva) for n, s in sva.items()}
    val_ap["vpd_only"] = wap(yva, va["vpd_kpa"].to_numpy(float), wva)
    best = max(models, key=lambda n: val_ap[n])   # chosen on validation, never on test

    yte = te["positive"].to_numpy(bool)
    wte = te["weight"].to_numpy(float)
    s_model = models[best].predict_proba(te[features])[:, 1]
    s_vpd = te["vpd_kpa"].to_numpy(float)
    ap_model, ap_vpd = wap(yte, s_model, wte), wap(yte, s_vpd, wte)
    base_rate = float(wte[yte].sum() / wte.sum())   # always-no-fire / chance level
    rel_gain = (ap_model - ap_vpd) / ap_vpd

    rng = np.random.default_rng(SEED)
    gains = []
    for _ in range(N_BOOT):
        idx = episode_bootstrap_indices(te, rng)
        yb = yte[idx]
        if yb.sum() == 0:
            continue
        gains.append(wap(yb, s_model[idx], wte[idx]) - wap(yb, s_vpd[idx], wte[idx]))
    lo, hi = (float(x) for x in np.percentile(gains, [2.5, 97.5]))

    thr_model = best_threshold(yva, sva[best], wva)
    thr_vpd = best_threshold(yva, va["vpd_kpa"].to_numpy(float), wva)
    pr_model = at_threshold(yte, s_model, wte, thr_model)
    pr_vpd = at_threshold(yte, s_vpd, wte, thr_vpd)
    brier = float(np.sum(wte * (s_model - yte) ** 2) / wte.sum())
    cal = calibration(yte, s_model, wte)
    ratio = float((wte * s_model).sum() / wte[yte].sum())
    rho = float(cal["predicted"].corr(cal["observed"], method="spearman"))
    cal_ok = CAL_RATIO[0] <= ratio <= CAL_RATIO[1] and rho >= CAL_MIN_SPEARMAN

    passed = rel_gain >= MIN_REL_GAIN and lo > 0 and cal_ok
    verdict = "trained model" if passed else "rule-based index, not trained"

    imp = permutation_importance(
        models[best], va[features], yva.astype(int), sample_weight=wva,
        scoring="average_precision", n_repeats=3, random_state=0)
    top = sorted(zip(features, imp.importances_mean), key=lambda x: -x[1])[:6]

    Path("data/processed").mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": models[best], "name": best, "features": features}, MODEL_OUT)
    card = {
        "verdict": verdict, "chosen_model": best, "splits": counts,
        "validation_pr_auc": val_ap,
        "test": {"pr_auc_model": ap_model, "pr_auc_vpd_only": ap_vpd, "base_rate": base_rate,
                 "relative_gain": float(rel_gain), "gain_ci95": [lo, hi],
                 "precision_recall_model": pr_model, "precision_recall_vpd_only": pr_vpd,
                 "brier_model": brier, "brier_no_fire": base_rate,
                 "calibration_ratio": ratio, "calibration_rank_corr": rho,
                 "calibration_bins": cal.round(8).to_dict(orient="records")},
        "top_features": [[n, float(v)] for n, v in top],
        "rule": {"min_relative_gain": MIN_REL_GAIN, "calibration_ratio": list(CAL_RATIO),
                 "calibration_min_spearman": CAL_MIN_SPEARMAN, "bootstrap": N_BOOT},
        "limitations": [
            "Relative model estimate, not a calibrated probability or a warning.",
            "Labels are satellite detections: include false alarms and prescribed burns, miss small fires.",
            "Trained in the Sierra Nevada outside Shaver Lake; 2020-2021 fires dominate training.",
            "Training uses reanalysis weather; live scoring uses forecasts.",
            "VPD is a daily dryness proxy (max temperature with min humidity).",
            "Each 500 m square uses weather from the nearest 0.25-degree point.",
        ],
        "versions": {"scikit-learn": sklearn.__version__, "pandas": pd.__version__,
                     "numpy": np.__version__},
    }
    Path(CARD_OUT).write_text(json.dumps(card, indent=2), encoding="utf-8")

    print(f"\nChosen on 2023 validation: {best} "
          f"(PR-AUC {val_ap[best]:.3g} vs VPD-only {val_ap['vpd_only']:.3g})")
    print(f"TEST 2024-2025 PR-AUC: model {ap_model:.3g}, VPD-only {ap_vpd:.3g}, chance {base_rate:.3g}")
    print(f"Relative gain over VPD-only {rel_gain:+.1%} (need >= +10%); "
          f"95% CI of the absolute gain [{lo:+.3g}, {hi:+.3g}] (need above 0)")
    print(f"Calibration: predicted/observed {ratio:.2f} (need 0.5-2), "
          f"bin ranking {rho:.2f} (need >= 0.8) -> {'ok' if cal_ok else 'NOT ok'}")
    print(f"At the validation threshold: model precision {pr_model['precision']:.3g} "
          f"recall {pr_model['recall']:.3g}; VPD-only precision {pr_vpd['precision']:.3g} "
          f"recall {pr_vpd['recall']:.3g}")
    print("Top drivers: " + ", ".join(n for n, _ in top))
    print(f"VERDICT: {verdict}")
    print(f"wrote {MODEL_OUT} and {CARD_OUT}")


if __name__ == "__main__":
    main()