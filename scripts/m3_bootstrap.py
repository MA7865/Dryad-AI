"""Episode-resampled bootstrap utilities for M3 metrics.

No data or model is run by this module. It provides deterministic offline
resampling helpers that keep entire fire episodes together and never resample
individual cells.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def episode_bootstrap_indices(
    frame: pd.DataFrame,
    rng: np.random.Generator,
    *,
    positive_episode_column: str = "episode_id",
) -> np.ndarray:
    """Return row indices resampled by positive fire episode.

    Negative and positive rows are kept in the result. Positive rows receive
    episode IDs; negative rows are assigned to fire-day strata. A negative
    fire-day stratum is date + spatial block, not a cell.
    """
    if "positive" not in frame.columns:
        raise ValueError("frame must contain a positive column")
    if "date" not in frame.columns:
        raise ValueError("frame must contain a date column")

    result = []
    positive = frame.loc[frame["positive"].fillna(False)]
    negative = frame.loc[~frame["positive"].fillna(False)]
    if positive_episode_column not in positive.columns:
        raise ValueError(f"frame must contain {positive_episode_column}")

    episode_groups = [group.index.to_numpy() for _, group in positive.groupby(positive_episode_column)]
    sampled_episode_groups = [
        episode_groups[int(i)]
        for i in rng.integers(0, len(episode_groups), len(episode_groups))
    ] if episode_groups else []
    result.extend(group for group in sampled_episode_groups)

    if not negative.empty:
        if "spatial_block" not in negative.columns:
            negative = negative.assign(spatial_block=negative["cx"] // 20)
        negative["_bootstrap_day"] = pd.to_datetime(negative["date"]).dt.normalize()
        negative_units = [
            group.index.to_numpy()
            for _, group in negative.groupby(["_bootstrap_day", "spatial_block"])
        ]
        if negative_units:
            sampled_negative_units = [
                negative_units[int(i)]
                for i in rng.integers(0, len(negative_units), len(negative_units))
            ]
            result.extend(group for group in sampled_negative_units)

    if not result:
        return np.array([], dtype=np.int64)
    return np.concatenate(result)
