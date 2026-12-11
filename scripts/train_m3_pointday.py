"""M3 retry, step 2 (Colab): point-day model, leave-one-year-out on 2018-2023.

The 2024-2025 test is opened only if the out-of-fold gate passes.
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
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TABLE = "data/training/m3_pointday_table.csv"
MODEL_OUT = "data/processed/m3_pointday_model.joblib"
CARD_OUT = "data/processed/m3_pointday_model_card.json"
WEATHER = ["vpd_kpa", "temp_c", "rh_pct", "wind_speed_ms", "wind_gust_ms",
           "precip_prev_1d", "precip_prev_7d", "precip_prev_30d",
           "vpd_3d_max", "vpd_7d_mean", "doy"]
N_BOOT = 1000
SEED = 20261201
MIN_REL_GAIN = 0.10
CAL_RATIO = (0.5, 2.0)
CAL_MIN_SPEARMAN = 0.8


def ap(y, s) -> float:
    return float(average_precision_score(y, s))


def make_models() -> dict:
    return {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000)),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=200, max_leaf_nodes=8,
            min_samples_leaf=100, l2_regularization=1.0, random_state=0),
    }


def main() -> None:
    t = pd.read_csv(TABLE, parse_dates=["date"])
    static = ["log_n_burnable", "mean_elev", "mean_slope"] + [
        c for c in t.columns if c.startswith("fuelshare_")]
    features = WEATHER + static
    dev = t[t["year"] <= 2023].reset_index(drop=True)
    test = t[t["year"] >= 2024].reset_index(drop=True)
    print(f"2018-2023: {len(dev)} point-days, {int(dev['positive'].sum())} positive; "
          f"2024-2025 (locked): {len(test)} point-days, {int(test['positive'].sum())} positive")

    # leave-one-year-out within 2018-2023 (the test is not touched here)
    oof = {n: np.zeros(len(dev)) for n in make_models()}
    oof_season = np.zeros(len(dev))
    years = sorted(dev["year"].unique())
    for year in years:
        hold = (dev["year"] == year).to_numpy()
        ytr = dev.loc[~hold, "positive"].astype(int)
        for name, model in make_models().items():
            model.fit(dev.loc[~hold, features], ytr)
            oof[name][hold] = model.predict_proba(dev.loc[hold, features])[:, 1]
        season = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4, random_state=0)
        season.fit(dev.loc[~hold, ["doy"]], ytr)
        oof_season[hold] = season.predict_proba(dev.loc[hold, ["doy"]])[:, 1]

    y = dev["positive"].to_numpy(bool)
    vpd = dev["vpd_kpa"].to_numpy(float)
    rows = []
    for year in years:
        m = (dev["year"] == year).to_numpy()
        row = {"year": year, "positives": int(y[m].sum()), "chance": float(y[m].mean()),
               "vpd_only": ap(y[m], vpd[m]), "season_only": ap(y[m], oof_season[m])}
        for name in oof:
            row[name] = ap(y[m], oof[name][m])
        rows.append(row)
    print("\nPR-AUC per held-out year (higher is better, chance = fire rate that year):")
    print(pd.DataFrame(rows).to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    pooled = {n: ap(y, s) for n, s in oof.items()}
    pooled["vpd_only"] = ap(y, vpd)
    pooled["season_only"] = ap(y, oof_season)
    pooled["chance"] = float(y.mean())
    best = max(oof, key=lambda n: pooled[n])
    gate_gain = pooled[best] / pooled["vpd_only"] - 1
    gate = gate_gain >= MIN_REL_GAIN
    print("\nPooled out-of-fold PR-AUC: " + ", ".join(f"{k} {v:.4f}" for k, v in pooled.items()))
    print(f"Best: {best}; gain over VPD-only {gate_gain:+.1%} (gate needs >= +10%) -> "
          f"{'PASS, opening the test' if gate else 'FAIL, test stays closed'}")

    card = {"attempt": 2, "unit": "weather point x day", "best_model": best,
            "oof_pr_auc": pooled, "gate_gain": float(gate_gain), "gate_passed": bool(gate),
            "features": features,
            "rule": {"min_relative_gain": MIN_REL_GAIN, "calibration_ratio": list(CAL_RATIO),
                     "calibration_min_spearman": CAL_MIN_SPEARMAN, "bootstrap_resamples": N_BOOT,
                     "bootstrap_unit": "year-week blocks, all points together"},
            "versions": {"scikit-learn": sklearn.__version__, "pandas": pd.__version__,
                         "numpy": np.__version__}}
    Path("data/processed").mkdir(parents=True, exist_ok=True)

    if not gate:
        card["verdict"] = "rule-based index, not trained"
        Path(CARD_OUT).write_text(json.dumps(card, indent=2), encoding="utf-8")
        print("\nVERDICT: rule-based index, not trained (2024-2025 test was not opened)")
        return

    final = make_models()[best]
    final.fit(dev[features], dev["positive"].astype(int))
    s = final.predict_proba(test[features])[:, 1]
    yt = test["positive"].to_numpy(bool)
    vt = test["vpd_kpa"].to_numpy(float)
    ap_m, ap_v, base = ap(yt, s), ap(yt, vt), float(yt.mean())
    rel = ap_m / ap_v - 1

    blocks = test["block"].to_numpy()
    groups = [np.flatnonzero(blocks == b) for b in np.unique(blocks)]
    rng = np.random.default_rng(SEED)
    gains = []
    for _ in range(N_BOOT):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        if yt[idx].sum() == 0:
            continue
        gains.append(ap(yt[idx], s[idx]) - ap(yt[idx], vt[idx]))
    lo, hi = (float(x) for x in np.percentile(gains, [2.5, 97.5]))

    bins = pd.qcut(pd.Series(s).rank(method="first"), 10, labels=False)
    cal = pd.DataFrame({"predicted": s, "observed": yt.astype(float), "b": bins}) \
        .groupby("b").mean()[["predicted", "observed"]]
    ratio = float(s.mean() / yt.mean())
    rho = float(cal["predicted"].corr(cal["observed"], method="spearman"))
    cal_ok = CAL_RATIO[0] <= ratio <= CAL_RATIO[1] and rho >= CAL_MIN_SPEARMAN
    brier = float(np.mean((s - yt) ** 2))
    brier_clim = float(np.mean((dev["positive"].mean() - yt) ** 2))

    disc_ok = rel >= MIN_REL_GAIN and lo > 0
    if not disc_ok:
        verdict = "rule-based index, not trained"
    elif cal_ok:
        verdict = "trained model"
    else:
        verdict = "trained model, relative score only"

    imp = permutation_importance(final, test[features], yt.astype(int),
                                 scoring="average_precision", n_repeats=3, random_state=0)
    top = sorted(zip(features, imp.importances_mean), key=lambda x: -x[1])[:6]

    card["verdict"] = verdict
    card["test"] = {"pr_auc_model": ap_m, "pr_auc_vpd_only": ap_v, "chance": base,
                    "relative_gain": float(rel), "gain_ci95": [lo, hi],
                    "calibration_ratio": ratio, "calibration_rank_corr": rho,
                    "brier_model": brier, "brier_constant_rate": brier_clim,
                    "calibration_bins": cal.round(6).to_dict(orient="records")}
    card["top_features"] = [[n, float(v)] for n, v in top]
    Path(CARD_OUT).write_text(json.dumps(card, indent=2), encoding="utf-8")
    if disc_ok:
        joblib.dump({"model": final, "name": best, "features": features}, MODEL_OUT)

    print(f"\nTEST 2024-2025 PR-AUC: model {ap_m:.4f}, VPD-only {ap_v:.4f}, chance {base:.4f}")
    print(f"Relative gain {rel:+.1%} (need >= +10%); 95% CI of the absolute gain "
          f"[{lo:+.4f}, {hi:+.4f}] (need above 0)")
    print(f"Calibration: predicted/observed {ratio:.2f} (need 0.5-2), bin ranking {rho:.2f} "
          f"(need >= 0.8) -> {'ok' if cal_ok else 'NOT ok'}")
    print(f"Brier: model {brier:.5f}, constant 2018-2023 rate {brier_clim:.5f}")
    print("Top drivers: " + ", ".join(n for n, _ in top))
    print(f"VERDICT: {verdict}")


if __name__ == "__main__":
    main()