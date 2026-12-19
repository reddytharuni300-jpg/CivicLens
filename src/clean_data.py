
import pandas as pd
from pathlib import Path

# Locate project folders
BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = BASE_DIR / "data" / "complaints_raw.csv"
OUTPUT_FILE = BASE_DIR / "data" / "complaints_cleaned.csv"

print("Starting CivicLens data cleaning...")

# 1. Load dataset
df = pd.read_csv(INPUT_FILE)

print("\nOriginal dataset shape:", df.shape)

# 2. Remove duplicate complaints
df.drop_duplicates(subset="unique_key", inplace=True)

# 3. Convert date columns
df["created_date"] = pd.to_datetime(
    df["created_date"], errors="coerce"
)

df["closed_date"] = pd.to_datetime(
    df["closed_date"], errors="coerce"
)

# 4. Remove records with invalid creation dates
df.dropna(subset=["created_date"], inplace=True)

# 5. Clean complaint categories
df["complaint_type"] = (
    df["complaint_type"]
    .fillna("Unknown")
    .str.strip()
    .str.title()
)

# 6. Clean location names
df["borough"] = (
    df["borough"]
    .fillna("Unknown")
    .str.strip()
    .str.upper()
)

# 7. Clean status
df["status"] = (
    df["status"]
    .fillna("Unknown")
    .str.strip()
    .str.title()
)

# 8. Convert latitude and longitude
df["latitude"] = pd.to_numeric(
    df["latitude"], errors="coerce"
)

df["longitude"] = pd.to_numeric(
    df["longitude"], errors="coerce"
)

# 9. Calculate complaint resolution time in hours
df["resolution_hours"] = (
    df["closed_date"] - df["created_date"]
).dt.total_seconds() / 3600

# Ignore negative resolution durations
df.loc[
    df["resolution_hours"] < 0,
    "resolution_hours"
] = None

# 10. Create resolution category
df["resolution_status"] = df["closed_date"].apply(
    lambda x: "Resolved" if pd.notna(x) else "Pending"
)

# 11. Save cleaned dataset
df.to_csv(OUTPUT_FILE, index=False)

# 12. Display cleaning report
print("\nData cleaning completed!")
print("--------------------------------")
print("Original records:", len(pd.read_csv(INPUT_FILE)))
print("Cleaned records:", len(df))
print("Duplicate records removed:",
      len(pd.read_csv(INPUT_FILE)) - len(df))

print("\nMissing values:")
print(df.isnull().sum())

print("\nComplaint categories:")
print(df["complaint_type"].value_counts().head(10))

print("\nResolution status:")
print(df["resolution_status"].value_counts())

print("\nAverage resolution time:",
      round(df["resolution_hours"].mean(), 2),
      "hours")

print("\nCleaned dataset saved at:")
print(OUTPUT_FILE)
