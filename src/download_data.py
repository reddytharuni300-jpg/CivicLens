
import requests
import pandas as pd
from pathlib import Path
from io import StringIO

# NYC 311 public dataset API
url = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"

params = {
    "$select": "unique_key,created_date,closed_date,complaint_type,borough,incident_zip,latitude,longitude,status",
    "$where": "latitude IS NOT NULL AND longitude IS NOT NULL",
    "$order": "created_date DESC",
    "$limit": 10000
}

print("Downloading civic complaint data...")

response = requests.get(url, params=params, timeout=60)
response.raise_for_status()

# Read downloaded CSV
df = pd.read_csv(StringIO(response.text))

# Save dataset inside data folder
project_folder = Path(__file__).resolve().parent.parent
output_folder = project_folder / "data"
output_folder.mkdir(exist_ok=True)

output_file = output_folder / "complaints_raw.csv"
df.to_csv(output_file, index=False)

print("\nDataset downloaded successfully!")
print("Total records:", len(df))
print("Total columns:", len(df.columns))
print("Saved at:", output_file)

print("\nFirst 5 records:")
print(df.head())
