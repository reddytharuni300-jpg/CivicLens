
from pathlib import Path

import pandas as pd
import streamlit as st

# =====================================================
# CIVICLENS - INDIAN CIVIC DATASET ANALYTICS
# =====================================================

st.set_page_config(
    page_title="CivicLens | Indian Civic Analytics",
    page_icon="🇮🇳",
    layout="wide"
)

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_PATH = BASE_DIR / "datasets" / "civic_complaints_india.csv"

# =====================================================
# DATASET LOADING
# =====================================================

@st.cache_data
def load_dataset(file_path, modified_time):
    encodings = ["utf-8", "utf-8-sig", "latin1"]

    for encoding in encodings:
        try:
            return pd.read_csv(
                file_path,
                encoding=encoding,
                sep=None,
                engine="python",
                on_bad_lines="skip"
            )
        except UnicodeDecodeError:
            continue

    raise ValueError("Unable to read the CSV file encoding.")

def find_column(columns, keywords):
    """Find a dataset column using possible column-name keywords."""
    for column in columns:
        normalized = str(column).lower().replace("_", " ").strip()

        if any(keyword in normalized for keyword in keywords):
            return column

    return None

def clean_category(series):
    return (
        series.fillna("Unknown")
        .astype(str)
        .str.strip()
        .replace("", "Unknown")
    )

# =====================================================
# PAGE HEADER
# =====================================================

st.title("🇮🇳 Indian Civic Dataset Analytics")

st.markdown(
    "Explore historical Indian civic complaint data "
    "to understand complaint patterns, categories, locations and trends."
)

st.divider()

# =====================================================
# CHECK DATASET
# =====================================================

if not DATASET_PATH.exists():
    st.error("Dataset file not found.")

    st.info(
        "Place your CSV file here:\n\n"
        "CivicLens/datasets/civic_complaints_india.csv"
    )

    st.stop()

try:
    df = load_dataset(
        str(DATASET_PATH),
        DATASET_PATH.stat().st_mtime
    )
except Exception as error:
    st.error(f"Unable to load dataset: {error}")
    st.stop()

if df.empty:
    st.warning("The dataset contains no records.")
    st.stop()

df.columns = [str(column).strip() for column in df.columns]

st.success("Indian civic dataset loaded successfully.")

# =====================================================
# AUTOMATIC COLUMN DETECTION
# =====================================================

columns = list(df.columns)

category_col = find_column(
    columns,
    ["complaint type", "category", "issue type", "complaint category"]
)

subcategory_col = find_column(
    columns,
    ["subcategory", "sub category", "sub-type", "sub type"]
)

status_col = find_column(
    columns,
    ["status", "complaint status", "current status"]
)

ward_col = find_column(
    columns,
    ["ward", "zone", "locality", "area"]
)

date_col = find_column(
    columns,
    ["created date", "complaint date", "created at", "date", "reported on"]
)

latitude_col = find_column(
    columns,
    ["latitude", "lat"]
)

longitude_col = find_column(
    columns,
    ["longitude", "long", "lng"]
)

# =====================================================
# OVERVIEW METRICS
# =====================================================

st.subheader("Dataset Overview")

total_records = len(df)
total_columns = len(df.columns)
missing_values = int(df.isna().sum().sum())

metric1, metric2, metric3, metric4 = st.columns(4)

metric1.metric("Total Complaints", f"{total_records:,}")
metric2.metric("Total Data Fields", total_columns)
metric3.metric("Missing Values", f"{missing_values:,}")
metric4.metric(
    "Duplicate Rows",
    f"{int(df.duplicated().sum()):,}"
)

st.divider()

# =====================================================
# COMPLAINT CATEGORY ANALYSIS
# =====================================================

st.subheader("Complaint Category Analysis")

if category_col:
    category_data = clean_category(df[category_col])

    category_counts = (
        category_data.value_counts()
        .head(15)
        .rename_axis("Category")
        .reset_index(name="Complaints")
    )

    st.bar_chart(
        category_counts.set_index("Category"),
        y="Complaints"
    )

    st.caption(f"Category field detected: {category_col}")
else:
    st.info("No complaint category column was automatically detected.")

# =====================================================
# STATUS ANALYSIS
# =====================================================

st.subheader("Complaint Status Analysis")

if status_col:
    status_data = clean_category(df[status_col])

    status_counts = (
        status_data.value_counts()
        .rename_axis("Status")
        .reset_index(name="Complaints")
    )

    st.bar_chart(
        status_counts.set_index("Status"),
        y="Complaints"
    )

    st.caption(f"Status field detected: {status_col}")
else:
    st.info("No complaint status column was detected.")

# =====================================================
# WARD / LOCATION ANALYSIS
# =====================================================

st.subheader("Ward-wise / Location-wise Analysis")

if ward_col:
    ward_data = clean_category(df[ward_col])

    ward_counts = (
        ward_data.value_counts()
        .head(15)
        .rename_axis("Ward / Location")
        .reset_index(name="Complaints")
    )

    st.bar_chart(
        ward_counts.set_index("Ward / Location"),
        y="Complaints"
    )

    st.caption(f"Location field detected: {ward_col}")
else:
    st.info("No ward or location column was detected.")

# =====================================================
# DATE-BASED ANALYSIS
# =====================================================

st.subheader("Complaint Trends Over Time")

if date_col:
    date_data = pd.to_datetime(
        df[date_col],
        errors="coerce",
        dayfirst=True
    )

    valid_dates = date_data.dropna()

    if not valid_dates.empty:
        monthly_data = (
            valid_dates.dt.to_period("M")
            .value_counts()
            .sort_index()
        )

        monthly_data.index = monthly_data.index.astype(str)

        st.line_chart(monthly_data)

        st.caption(f"Date field detected: {date_col}")
    else:
        st.info("The detected date column contains no usable dates.")
else:
    st.info("No date column was detected.")

# =====================================================
# LOCATION COORDINATES
# =====================================================

st.subheader("Geographic Data Availability")

if latitude_col and longitude_col:
    latitude = pd.to_numeric(df[latitude_col], errors="coerce")
    longitude = pd.to_numeric(df[longitude_col], errors="coerce")

    location_data = pd.DataFrame({
        "latitude": latitude,
        "longitude": longitude
    }).dropna()

    location_data = location_data[
        location_data["latitude"].between(-90, 90)
        & location_data["longitude"].between(-180, 180)
    ]

    st.metric("Valid Geographic Records", f"{len(location_data):,}")

    if not location_data.empty:
        st.map(location_data)

else:
    st.info(
        "Latitude and longitude columns were not both detected. "
        "A geographic map cannot be displayed."
    )

# =====================================================
# FILTER AND EXPLORE DATA
# =====================================================

st.divider()
st.subheader("Explore Historical Complaints")

filtered_df = df.copy()

if category_col:
    available_categories = sorted(
        clean_category(df[category_col]).unique().tolist()
    )

    selected_categories = st.multiselect(
        "Filter by complaint category",
        available_categories,
        key="dataset_category_filter"
    )

    if selected_categories:
        filtered_df = filtered_df[
            clean_category(filtered_df[category_col]).isin(
                selected_categories
            )
        ]

if status_col:
    available_statuses = sorted(
        clean_category(df[status_col]).unique().tolist()
    )

    selected_statuses = st.multiselect(
        "Filter by complaint status",
        available_statuses,
        key="dataset_status_filter"
    )

    if selected_statuses:
        filtered_df = filtered_df[
            clean_category(filtered_df[status_col]).isin(
                selected_statuses
            )
        ]

st.write(f"Showing **{len(filtered_df):,}** matching records.")

st.dataframe(
    filtered_df.head(500),
    use_container_width=True,
    hide_index=True
)

csv_data = filtered_df.to_csv(index=False).encode("utf-8")

st.download_button(
    "Download Filtered Dataset",
    data=csv_data,
    file_name="civiclens_filtered_historical_complaints.csv",
    mime="text/csv",
    key="download_historical_dataset"
)

# =====================================================
# DATASET INFORMATION
# =====================================================

with st.expander("View Dataset Structure"):
    structure = pd.DataFrame({
        "Column": df.columns,
        "Data Type": [str(dtype) for dtype in df.dtypes],
        "Missing Values": df.isna().sum().values
    })

    st.dataframe(
        structure,
        use_container_width=True,
        hide_index=True
    )

st.divider()

st.markdown(
    """
    <div style="text-align:center;color:#718096;padding:15px;">
        <b>CivicLens</b><br>
        Smart City Complaint & Resolution Analytics<br>
        Indian Historical Civic Dataset Module
    </div>
    """,
    unsafe_allow_html=True
)