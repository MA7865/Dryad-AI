"""M3 attempt 4 (Colab): ignition-only point-day model, leave-one-year-out over 2018-2025.

Cross-validated estimate only: 2024-2025 were inspected in attempts 1 and 2,
so there is no clean locked test left.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TABLE = "data/training/m3_pointday_table_ign.csv"
EXPORT_OUT = "data/processed/m3_ign_logistic.json"
CARD_OUT = "data/processed/m3_ign_model_card.json"
# direction each feature is allowed to push risk in the boosted model (+1 up, -1 down, 0 free)
CONSTRAINTS = {
    "vpd_kpa": 1, "temp_c": 1, "rh_pct": -1, "wind_speed_ms": 1, "wind_gust_ms": 1,
    "precip_prev_1d": -1, "precip_prev_7d": -1, "precip_prev_30d": -1,
    "vpd_3d_max": 1, "vpd_7d_mean": 1, "vpd_14d_mean": 1, "temp_7d_mean": 1,
    "wind_3d_max": 1, "dry_days": 1, "doy_sin": 0, "doy_cos": 0,
}
FEATURES = list(CONSTRAINTS)
N_BOOT = 1000
SEED = 20261204
MIN_REL_GAIN = 0.10
MIN_WINS = 5


def ap(y, s) -> float:
    return float(average_precision_score(y, s))


def logistic():
    return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))


def boosted():
    return HistGradientBoostingClassifier(
        learning_rate=0.05, max_iter=200, max_leaf_nodes=6, min_samples_leaf=200,
        l2_regularization=1.0, monotonic_cst=[CONSTRAINTS[f] for f in FEATURES],
        random_state=0)


def main() -> None:
    t = pd.read_csv(TABLE, parse_dates=["date"])
    t["doy_sin"] = np.sin(2 * np.pi * t["doy"] / 365.25)
    t["doy_cos"] = np.cos(2 * np.pi * t["doy"] / 365.25)
    static = ["log_n_burnable", "mean_elev", "mean_slope"] + [
        c for c in t.columns if c.startswith("fuelshare_")]
    X = t[FEATURES]
    y = t["positive"].to_numpy(bool)
    yi = y.astype(int)
    vpd = t["vpd_kpa"].to_numpy(float)
    years = sorted(int(v) for v in t["year"].unique())
    print(f"{len(t)} point-days, {int(y.sum())} ignition point-days, years {years[0]}-{years[-1]}")

    oof = {k: np.zeros(len(t)) for k in ("logistic", "boosted", "season_only", "static_only")}
    for year in years:
        hold = (t["year"] == year).to_numpy()
        for name, make in (("logistic", logistic), ("boosted", boosted)):
            model = make().fit(X.loc[~hold], yi[~hold])
            oof[name][hold] = model.predict_proba(X.loc[hold])[:, 1]
        season = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4, random_state=0)
        season.fit(t.loc[~hold, ["doy_sin", "doy_cos"]], yi[~hold])
        oof["season_only"][hold] = season.predict_proba(t.loc[hold, ["doy_sin", "doy_cos"]])[:, 1]
        place = logistic().fit(t.loc[~hold, static], yi[~hold])      # "where", no weather
        oof["static_only"][hold] = place.predict_proba(t.loc[hold, static])[:, 1]

    rows, wins = [], {"logistic": 0, "boosted": 0}
    for year in years:
        m = (t["year"] == year).to_numpy()
        row = {"year": year, "positives": int(y[m].sum()), "chance": float(y[m].mean()),
               "vpd_only": ap(y[m], vpd[m])}
        for k in oof:
            row[k] = ap(y[m], oof[k][m])
        row["pred_over_obs"] = float(oof["logistic"][m].mean() / y[m].mean())
        for k in wins:
            wins[k] += int(row[k] > row["vpd_only"])
        rows.append(row)
    print("\nPR-AUC per held-out year (chance = that year's ignition rate):")
    print(pd.DataFrame(rows).to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    pooled = {k: ap(y, s) for k, s in oof.items()}
    pooled["vpd_only"] = ap(y, vpd)
    pooled["chance"] = float(y.mean())
    gain = pooled["logistic"] / pooled["vpd_only"] - 1

    blocks = t["block"].to_numpy()
    groups = [np.flatnonzero(blocks == b) for b in np.unique(blocks)]
    rng = np.random.default_rng(SEED)
    gains = []
    for _ in range(N_BOOT):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        if y[idx].sum() == 0:
            continue
        gains.append(ap(y[idx], oof["logistic"][idx]) - ap(y[idx], vpd[idx]))
    lo, hi = (float(v) for v in np.percentile(gains, [2.5, 97.5]))

    checks = {
        "gain_at_least_10pct": bool(gain >= MIN_REL_GAIN),
        "ci_above_zero": bool(lo > 0),
        "wins_5_of_8_years": bool(wins["logistic"] >= MIN_WINS),
        "beats_season_only": bool(pooled["logistic"] > pooled["season_only"]),
    }
    label = ("trained model, cross-validated" if all(checks.values())
             else "trained model, experimental (did not meet criteria)")

    final = logistic().fit(X, yi)
    scaler = final.named_steps["standardscaler"]
    lr = final.named_steps["logisticregression"]
    p_all = final.predict_proba(X)[:, 1]
    drivers = sorted(zip(FEATURES, (float(c) for c in lr.coef_[0])), key=lambda x: -abs(x[1]))

    Path("data/processed").mkdir(parents=True, exist_ok=True)
    export = {"features": FEATURES, "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
              "coef": lr.coef_[0].tolist(), "intercept": float(lr.intercept_[0]),
              "score_quantiles": np.percentile(p_all, np.arange(101)).tolist(),
              "trained_on": "May-Sep ignition point-days 2018-2025", "label": label}
    Path(EXPORT_OUT).write_text(json.dumps(export), encoding="utf-8")
    card = {"attempt": 4, "label": label, "checks": checks, "pooled_pr_auc": pooled,
            "relative_gain_vs_vpd_only": float(gain), "gain_ci95": [lo, hi],
            "wins_vs_vpd_only": wins, "per_year": rows,
            "drivers_standardized_coef": drivers,
            "evaluation": "leave-one-year-out 2018-2025; 2024-2025 previously inspected, so no locked test",
            "versions": {"scikit-learn": sklearn.__version__, "pandas": pd.__version__,
                         "numpy": np.__version__}}
    Path(CARD_OUT).write_text(json.dumps(card, indent=2), encoding="utf-8")

    print("\nPooled out-of-fold PR-AUC: " + ", ".join(f"{k} {v:.4f}" for k, v in pooled.items()))
    print(f"Logistic gain over VPD-only {gain:+.1%} (need >= +10%); 95% CI of the absolute gain "
          f"[{lo:+.4f}, {hi:+.4f}] (need above 0)")
    print(f"Years where it beats VPD-only: logistic {wins['logistic']}/8, boosted {wins['boosted']}/8 (need 5+)")
    print("Checks: " + ", ".join(f"{k}={'yes' if v else 'NO'}" for k, v in checks.items()))
    print("Strongest drivers (standardized): " + ", ".join(f"{n} {c:+.2f}" for n, c in drivers[:6]))
    print(f"LABEL: {label}")
    print(f"wrote {EXPORT_OUT} and {CARD_OUT}")


if __name__ == "__main__":
    main()