
import pandas as pd
from sqlalchemy import create_engine, URL
from pathlib import Path

# Project directory
BASE_DIR = Path(__file__).resolve().parent.parent

# CSV file
CSV_FILE = BASE_DIR / "data" / "complaints_cleaned.csv"

# MySQL connection details
DB_USER = "root"
DB_PASSWORD = "MySql@1234"
DB_HOST = "localhost"
DB_PORT = 3306
DB_NAME = "civiclens"

try:
    # Read cleaned dataset
    df = pd.read_csv(CSV_FILE)

    # Convert dates
    df["created_date"] = pd.to_datetime(
        df["created_date"], errors="coerce"
    )

    df["closed_date"] = pd.to_datetime(
        df["closed_date"], errors="coerce"
    )

    # Create MySQL connection
    connection_url = URL.create(
        drivername="mysql+pymysql",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME
    )

    engine = create_engine(connection_url)

    # Insert records into MySQL
    df.to_sql(
        name="complaints",
        con=engine,
        if_exists="append",
        index=False,
        chunksize=500
    )

    print("Data successfully imported into MySQL!")
    print("Total records imported:", len(df))

    engine.dispose()

except Exception as e:
    print("Database import failed!")
    print("Error:", e)
