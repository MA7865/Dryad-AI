
import pandas as pd

df = pd.read_csv(
    "data/training/m3_pointday_table_ign.csv"
)

print("\n=== YEARLY DISTRIBUTION ===")
print(df.groupby("year").agg(
    rows=("positive", "size"),
    positives=("positive", "sum"),
    points=("weather_point_id", "nunique")
))

print("\n=== SPATIAL SPLIT ===")
print(df.groupby("split").agg(
    rows=("positive", "size"),
    positives=("positive", "sum"),
    points=("weather_point_id", "nunique")
))

print("\n=== EPISODE INFORMATION ===")
print("Unique episode IDs:",
      df["episode_id"].nunique())

print("Positive rows with episode IDs:",
      df.loc[df["positive"], "episode_id"].notna().sum())

print("Unique positive episodes:",
      df.loc[df["positive"], "episode_id"].nunique())

print("\n=== DUPLICATES ===")
print("Duplicate point-days:",
      df.duplicated(
          ["weather_point_id", "date"]
      ).sum())

print("\n=== POINT DISTRIBUTION ===")
print(df.groupby("weather_point_id")["positive"].agg(
    ["count", "sum", "mean"]
).describe())

print("\n=== SPLIT VALUES ===")
print(df["split"].value_counts())
