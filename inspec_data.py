import pandas as pd

path = "data/training/m3_pointday_table_ign.csv"

df = pd.read_csv(path)

print("\nSHAPE")
print(df.shape)

print("\nCOLUMNS")
print(df.columns.tolist())

print("\nDATA TYPES")
print(df.dtypes)

print("\nMISSING VALUES")
print(df.isna().sum())

print("\nFIRST 5 ROWS")
print(df.head())

print("\nTARGET DISTRIBUTION")
print(df.iloc[:, -1].value_counts())
print(pd.crosstab(
    df["positive"],
    df["n_ignitions"].notna()
))

print("\nPositive rows:")
print(df.loc[df["positive"], "n_ignitions"].describe())

print("\nNegative rows with ignition counts:")
print(df.loc[~df["positive"], "n_ignitions"].notna().sum())