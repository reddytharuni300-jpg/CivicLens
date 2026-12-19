
from sqlalchemy import text
from math import radians, sin, cos, sqrt, atan2, isfinite


# ==========================================
# 1. BASE PRIORITY SCORES
# ==========================================

ISSUE_PRIORITY = {
    "Open Manhole": 95,
    "Waterlogging / Drainage": 85,
    "Pothole / Road Damage": 75,
    "Water Leakage": 70,
    "Broken Streetlight": 65,
    "Garbage / Waste": 55,
    "Damaged Footpath": 50,
    "Other": 40
}


# ==========================================
# 2. SEVERITY ADJUSTMENTS
# ==========================================

SEVERITY_BONUS = {
    "critical": 15,
    "high": 10,
    "medium": 5,
    "low": 0,
    "unknown": 0
}

DUPLICATE_RADIUS_METERS = 100
MAX_DUPLICATE_BONUS = 20


# ==========================================
# 3. NORMALIZE SEVERITY
# ==========================================

def normalize_severity(severity):

    value = str(severity or "").strip().lower()

    if not value:
        return "unknown"

    if "critical" in value:
        return "critical"

    if "high" in value:
        return "high"

    if "moderate" in value or "medium" in value:
        return "medium"

    if "low" in value:
        return "low"

    return "unknown"


# ==========================================
# 4. DISTANCE BETWEEN GPS COORDINATES
# ==========================================

def calculate_distance(lat1, lon1, lat2, lon2):

    earth_radius = 6371000

    coordinates = [
        float(lat1),
        float(lon1),
        float(lat2),
        float(lon2)
    ]

    if not all(isfinite(value) for value in coordinates):
        raise ValueError("GPS coordinates must be valid numbers.")

    lat1, lon1, lat2, lon2 = coordinates

    if not (
        -90 <= lat1 <= 90
        and -90 <= lat2 <= 90
        and -180 <= lon1 <= 180
        and -180 <= lon2 <= 180
    ):
        raise ValueError("GPS coordinates are outside valid ranges.")

    lat1 = radians(lat1)
    lon1 = radians(lon1)
    lat2 = radians(lat2)
    lon2 = radians(lon2)

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1

    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1) * cos(lat2)
        * sin(delta_lon / 2) ** 2
    )

    # Protect against floating-point rounding errors.
    a = max(0.0, min(1.0, a))

    c = 2 * atan2(sqrt(a), sqrt(1 - a))

    return earth_radius * c


# ==========================================
# 5. PRIORITY LEVEL
# ==========================================

def get_priority_level(score):

    if score >= 80:
        return "Critical"

    elif score >= 65:
        return "High"

    elif score >= 45:
        return "Medium"

    return "Low"


# ==========================================
# 6. VALIDATE GPS COORDINATES
# ==========================================

def validate_coordinates(latitude, longitude):

    if latitude is None or longitude is None:
        return None, None

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        raise ValueError("GPS coordinates must be numeric.")

    if not (
        isfinite(latitude)
        and isfinite(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    ):
        raise ValueError("Invalid GPS coordinates.")

    return latitude, longitude


# ==========================================
# 7. FIND SIMILAR COMPLAINTS
# ==========================================

def find_duplicate_complaints(
    engine,
    category,
    address,
    latitude=None,
    longitude=None,
    radius_meters=DUPLICATE_RADIUS_METERS
):

    radius_meters = float(radius_meters)

    if not isfinite(radius_meters) or radius_meters <= 0:
        raise ValueError("Duplicate radius must be positive.")

    latitude, longitude = validate_coordinates(
        latitude,
        longitude
    )

    if latitude is not None and longitude is not None:

        lat_delta = radius_meters / 111000

        lon_scale = max(
            abs(cos(radians(latitude))),
            0.000001
        )

        lon_delta = radius_meters / (
            111000 * lon_scale
        )

        query = text("""
            SELECT
                complaint_id,
                latitude,
                longitude,
                address
            FROM citizen_complaints
            WHERE LOWER(TRIM(ai_category)) =
                  LOWER(TRIM(:category))
            AND (
                (
                    latitude BETWEEN :min_lat AND :max_lat
                    AND longitude BETWEEN :min_lon AND :max_lon
                )
                OR LOWER(TRIM(address)) =
                   LOWER(TRIM(:address))
            )
        """)

        params = {
            "category": category or "",
            "min_lat": max(-90, latitude - lat_delta),
            "max_lat": min(90, latitude + lat_delta),
            "min_lon": max(-180, longitude - lon_delta),
            "max_lon": min(180, longitude + lon_delta),
            "address": address or ""
        }

    else:

        if not address or not address.strip():
            return 0

        query = text("""
            SELECT complaint_id
            FROM citizen_complaints
            WHERE LOWER(TRIM(ai_category)) =
                  LOWER(TRIM(:category))
            AND LOWER(TRIM(address)) =
                LOWER(TRIM(:address))
        """)

        params = {
            "category": category or "",
            "address": address.strip()
        }

    with engine.connect() as connection:
        records = connection.execute(
            query,
            params
        ).mappings().all()

    duplicate_ids = set()

    for record in records:

        complaint_id = record["complaint_id"]

        existing_address = (
            record.get("address") or ""
        )

        # Same category and exact normalized address.
        same_address = (
            bool(address)
            and existing_address.strip().lower()
            == address.strip().lower()
        )

        if same_address:
            duplicate_ids.add(complaint_id)
            continue

        existing_lat = record.get("latitude")
        existing_lon = record.get("longitude")

        if (
            latitude is not None
            and longitude is not None
            and existing_lat is not None
            and existing_lon is not None
        ):

            distance = calculate_distance(
                latitude,
                longitude,
                existing_lat,
                existing_lon
            )

            if distance <= radius_meters:
                duplicate_ids.add(complaint_id)

    return len(duplicate_ids)


# ==========================================
# 8. CALCULATE FINAL PRIORITY
# ==========================================

def calculate_priority(
    engine,
    category,
    address,
    severity=None,
    latitude=None,
    longitude=None
):

    # Base score from civic issue category.
    base_score = ISSUE_PRIORITY.get(
        category,
        ISSUE_PRIORITY["Other"]
    )

    # Normalize AI severity output.
    severity_key = normalize_severity(severity)

    severity_bonus = SEVERITY_BONUS.get(
        severity_key,
        0
    )

    # Count similar complaints using GPS/address.
    duplicate_count = find_duplicate_complaints(
        engine=engine,
        category=category,
        address=address,
        latitude=latitude,
        longitude=longitude
    )

    # Increase priority when multiple citizens
    # report the same issue.
    duplicate_bonus = min(
        duplicate_count * 5,
        MAX_DUPLICATE_BONUS
    )

    # Final score cannot exceed 100.
    priority_score = min(
        base_score + severity_bonus + duplicate_bonus,
        100
    )

    priority_score = int(priority_score)

    priority_level = get_priority_level(
        priority_score
    )

    return {
        "score": priority_score,
        "level": priority_level,
        "duplicate_reports": duplicate_count,
        "base_score": base_score,
        "severity_bonus": severity_bonus,
        "duplicate_bonus": duplicate_bonus,
        "severity_category": severity_key,
        "priority_reason": (
            f"{category or 'Other'}: "
            f"base {base_score} + "
            f"severity {severity_bonus} + "
            f"duplicate reports {duplicate_bonus}"
        )
    }
