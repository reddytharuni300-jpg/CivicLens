
import streamlit as st
import pandas as pd
import requests
from pathlib import Path


# =====================================================
# 1. PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="CivicLens | Indian Civic Datasets",
    page_icon="🇮🇳",
    layout="wide"
)

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_DIR = BASE_DIR / "datasets"
DATASET_DIR.mkdir(exist_ok=True)


# =====================================================
# 2. DATA SOURCE
# =====================================================

GHMC_WARD_API = (
    "https://gisserver.neogeoinfo.in/server/rest/services/"
    "GHMC/ghmc_hyd/MapServer/11/query"
)


# =====================================================
# 3. FETCH GHMC WARD DATA
# =====================================================

@st.cache_data(ttl=86400, show_spinner=False)
def load_ghmc_wards():

    params = {
        "where": "1=1",
        "outFields": "ward,zone,circle,area_in_sq,lat,long",
        "returnGeometry": "false",
        "f": "json"
    }

    response = requests.get(
        GHMC_WARD_API,
        params=params,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if "error" in result:
        raise RuntimeError(
            result["error"].get("message", "GHMC GIS API error")
        )

    records = result.get("features", [])

    if not records:
        raise ValueError(
            "No ward records were returned by the GIS service."
        )

    data = pd.DataFrame(
        [record.get("attributes", {}) for record in records]
    )

    required_columns = [
        "ward",
        "zone",
        "circle",
        "area_in_sq",
        "lat",
        "long"
    ]

    for column in required_columns:
        if column not in data.columns:
            data[column] = None

    data["lat"] = pd.to_numeric(
        data["lat"], errors="coerce"
    )

    data["long"] = pd.to_numeric(
        data["long"], errors="coerce"
    )

    data["area_in_sq"] = pd.to_numeric(
        data["area_in_sq"], errors="coerce"
    )

    data = data.drop_duplicates(
        subset=["ward", "zone", "circle"]
    )

    return data


# =====================================================
# 4. LOAD LOCAL INDIAN DATASETS
# =====================================================

def load_local_datasets():

    csv_files = list(DATASET_DIR.glob("*.csv"))

    datasets = {}

    for file in csv_files:

        try:

            datasets[file.name] = pd.read_csv(file)

        except Exception:
            continue

    return datasets


# =====================================================
# 5. HEADER
# =====================================================

st.title("🇮🇳 CivicLens – Indian Civic Datasets")

st.write(
    "Explore Indian urban infrastructure and "
    "municipal datasets for civic issue analysis."
)

st.info(
    "Initial integration uses Hyderabad GHMC ward GIS data. "
    "Other city datasets can be added as CSV files."
)


# =====================================================
# 6. DATA SOURCE STATUS
# =====================================================

st.markdown("## 📡 GHMC GIS Dataset")

st.caption(
    "Source: GHMC ward boundaries GIS service, Layer 11"
)

with st.spinner("Fetching Hyderabad ward information..."):

    try:

        wards = load_ghmc_wards()

        st.success(
            "GHMC ward dataset loaded successfully."
        )

        # -------------------------------------------------
        # KPI METRICS
        # -------------------------------------------------

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "Ward Records",
                len(wards)
            )

        with col2:
            st.metric(
                "Zones",
                wards["zone"].nunique()
            )

        with col3:
            st.metric(
                "Circles",
                wards["circle"].nunique()
            )

        st.divider()

        # -------------------------------------------------
        # DATA TABLE
        # -------------------------------------------------

        st.markdown("### 🏙️ Hyderabad Ward Information")

        st.dataframe(
            wards,
            use_container_width=True,
            hide_index=True
        )

        # -------------------------------------------------
        # WARD MAP
        # -------------------------------------------------

        st.markdown("### 📍 Ward Location Map")

        map_data = wards.dropna(
            subset=["lat", "long"]
        )

        if not map_data.empty:

            map_data = map_data.rename(
                columns={
                    "lat": "latitude",
                    "long": "longitude"
                }
            )

            st.map(
                map_data[["latitude", "longitude"]],
                zoom=9
            )

        else:

            st.warning(
                "The GIS service did not provide usable "
                "latitude and longitude values for mapping."
            )

        # -------------------------------------------------
        # FILTER
        # -------------------------------------------------

        st.markdown("### 🔎 Filter Ward Information")

        zones = sorted(
            wards["zone"].dropna().astype(str).unique()
        )

        selected_zones = st.multiselect(
            "Select Zone",
            zones,
            default=zones
        )

        filtered_wards = wards[
            wards["zone"].astype(str).isin(selected_zones)
        ]

        st.dataframe(
            filtered_wards,
            use_container_width=True,
            hide_index=True
        )

        # -------------------------------------------------
        # DOWNLOAD
        # -------------------------------------------------

        csv_data = wards.to_csv(index=False).encode("utf-8")

        st.download_button(
            "⬇️ Download GHMC Ward Dataset",
            data=csv_data,
            file_name="ghmc_ward_dataset.csv",
            mime="text/csv"
        )

        # -------------------------------------------------
        # SAVE DATASET
        # -------------------------------------------------

        wards.to_csv(
            DATASET_DIR / "ghmc_ward_dataset.csv",
            index=False
        )

        st.success(
            "Ward dataset saved in the CivicLens datasets folder."
        )

    except Exception as e:

        st.error(
            f"Unable to load GHMC ward dataset: {e}"
        )

        st.info(
            "Check your internet connection and try again. "
            "You can still use previously downloaded CSV datasets."
        )


# =====================================================
# 7. OTHER INDIAN DATASETS
# =====================================================

st.divider()

st.markdown("## 📂 Additional Indian Civic Datasets")

st.write(
    "Place downloaded Indian civic CSV datasets "
    "inside the CivicLens/datasets folder."
)

local_datasets = load_local_datasets()

if local_datasets:

    selected_dataset = st.selectbox(
        "Choose a dataset",
        list(local_datasets.keys())
    )

    selected_data = local_datasets[selected_dataset]

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric(
            "Total Records",
            len(selected_data)
        )

    with col2:
        st.metric(
            "Total Columns",
            len(selected_data.columns)
        )

    with col3:
        st.metric(
            "Missing Values",
            int(selected_data.isna().sum().sum())
        )

    st.dataframe(
        selected_data.head(500),
        use_container_width=True
    )

else:

    st.warning(
        "No additional CSV datasets found yet. "
        "The GHMC ward dataset will be downloaded automatically "
        "when the GIS service is available."
    )


# =====================================================
# 8. DATASET REFERENCES
# =====================================================

st.divider()

st.markdown("## 🔗 Indian Dataset Sources")

st.markdown("""
1. [Smart Cities Open Data Portal](https://smartcities.data.gov.in/)
2. [India Urban Data Exchange](https://central-catalogue.iudx.org.in/)
3. [Hyderabad Urban Observatory](https://hyderabad.urbanobservatory.in/data/)
4. [GHMC GIS Infrastructure Service](https://gisserver.neogeoinfo.in/server/rest/services/GHMC/ghmc_hyd/MapServer)
5. [Open Government Data Platform India](https://data.gov.in/)
""")

st.caption(
    "Always check the source, publication date, "
    "coverage and licence before using a dataset in analysis."
)

st.divider()

st.markdown(
    "<div style='text-align:center;color:gray;'>"
    "CivicLens | Indian Smart City Data Intelligence"
    "</div>",
    unsafe_allow_html=True
)
