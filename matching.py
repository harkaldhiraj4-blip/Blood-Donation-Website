"""Blood compatibility, eligibility screening, and location distance helpers."""

import math

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")

# Map recipient blood group -> compatible donor blood groups (exact match first).
COMPATIBLE_DONORS = {
    "A+": ["A+", "A-", "O+", "O-"],
    "A-": ["A-", "O-"],
    "B+": ["B+", "B-", "O+", "O-"],
    "B-": ["B-", "O-"],
    "AB+": ["AB+", "AB-", "A+", "A-", "B+", "B-", "O+", "O-"],
    "AB-": ["AB-", "A-", "B-", "O-"],
    "O+": ["O+", "O-"],
    "O-": ["O-"],
}

# Screening conditions that temporarily or permanently defer blood donation.
DEFERRAL_CONDITIONS = {
    "Hepatitis B or C",
    "HIV / AIDS",
    "Malaria (Recent)",
    "Anemia / Low Hemoglobin",
    "Heart Disease",
    "Recent Surgery / Tattoo (< 6 months)",
}

ALL_SCREENING_CONDITIONS = [
    "None / Healthy",
    "Diabetes (Controlled)",
    "Hypertension (Controlled)",
    "Anemia / Low Hemoglobin",
    "Malaria (Recent)",
    "Hepatitis B or C",
    "HIV / AIDS",
    "Heart Disease",
    "Recent Surgery / Tattoo (< 6 months)",
]

# Built-in neighborhood/city coordinates so location matching works cleanly offline.
KNOWN_LOCATIONS = {
    "downtown central": (28.6139, 77.2090),
    "connaught place, delhi": (28.6315, 77.2167),
    "south extension, delhi": (28.5672, 77.2210),
    "rohini, delhi": (28.7495, 77.0565),
    "noida sector 18": (28.5708, 77.3261),
    "gurgaon cyber city": (28.4950, 77.0895),
    "indiranagar, bengaluru": (12.9784, 77.6408),
    "koramangala, bengaluru": (12.9352, 77.6245),
    "whitefield, bengaluru": (12.9698, 77.7500),
    "jayanagar, bengaluru": (12.9308, 77.5838),
    "andheri west, mumbai": (19.1364, 72.8296),
    "bandra west, mumbai": (19.0596, 72.8295),
    "dadar, mumbai": (19.0178, 72.8478),
    "powai, mumbai": (19.1176, 72.9060),
    "banjara hills, hyderabad": (17.4156, 78.4347),
    "madhapur, hyderabad": (17.4483, 78.3915),
    "anna nagar, chennai": (13.0850, 77.2100),
    "salt lake, kolkata": (22.5867, 88.4171),
    "shivajinagar, pune": (18.5308, 73.8475),
}


def resolve_coordinates(location_name: str, latitude=None, longitude=None):
    """Return (lat, lng) floats if provided or found in KNOWN_LOCATIONS, else (None, None)."""
    if latitude is not None and longitude is not None:
        try:
            lat = float(latitude)
            lng = float(longitude)
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                return lat, lng
        except (TypeError, ValueError):
            pass

    key = (location_name or "").strip().lower()
    if not key:
        return None, None
    if key in KNOWN_LOCATIONS:
        return KNOWN_LOCATIONS[key]
    for known_name, coords in KNOWN_LOCATIONS.items():
        if key in known_name or known_name in key:
            return coords
    return None, None


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance between two coordinates in kilometers."""
    earth_radius_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(earth_radius_km * c, 2)


def evaluate_eligibility(consent_given: bool, conditions: list[str]) -> tuple[bool, str]:
    """Determine if a donor is eligible based on consent and screening conditions."""
    if not consent_given:
        return False, "Consent required before appearing in donor search."

    flagged = [c for c in conditions if c in DEFERRAL_CONDITIONS]
    if flagged:
        return False, f"Medical deferral based on reported condition(s): {', '.join(flagged)}."

    return True, "Eligible to donate."


def compute_location_score(
    req_location: str,
    req_lat,
    req_lng,
    donor_location: str,
    donor_lat,
    donor_lng,
    max_radius_km: float = 50.0,
) -> tuple[bool, float | None, str]:
    """Check if donor is in or near the requested area.

    Returns (is_nearby, distance_km_or_none, proximity_label).
    """
    req_norm = (req_location or "").strip().lower()
    donor_norm = (donor_location or "").strip().lower()
    if not req_norm and req_lat is None and req_lng is None:
        return True, None, "Available · Enter location to calculate distance"

    text_match = bool(
        req_norm
        and donor_norm
        and (
            req_norm in donor_norm
            or donor_norm in req_norm
            or any(
                part.strip() in donor_norm
                for part in req_norm.split(",")
                if len(part.strip()) >= 3
            )
        )
    )

    if (
        req_lat is not None
        and req_lng is not None
        and donor_lat is not None
        and donor_lng is not None
    ):
        dist = haversine_km(req_lat, req_lng, donor_lat, donor_lng)
        if dist <= max_radius_km:
            if dist <= 2.0:
                label = f"{dist:.1f} km · Very Close"
            elif dist <= 10.0:
                label = f"{dist:.1f} km · Nearby"
            else:
                label = f"{dist:.1f} km · In Radius"
            return True, dist, label
        if text_match:
            return True, dist, f"{dist:.1f} km · Area Name Match"
        return False, dist, f"{dist:.1f} km · Outside Radius"

    if text_match:
        return True, None, "Same Area Match"

    return False, None, "Different Area"


def rank_matching_donors(
    donors: list[dict],
    blood_group: str,
    req_location: str,
    req_lat=None,
    req_lng=None,
    radius_km: float = 50.0,
    include_compatible: bool = True,
) -> list[dict]:
    """Filter and sort eligible, available donors by exact blood match and proximity."""
    if blood_group not in BLOOD_GROUPS:
        return []

    allowed_groups = (
        COMPATIBLE_DONORS[blood_group] if include_compatible else [blood_group]
    )

    matches = []
    for donor in donors:
        if not donor.get("is_available") or not donor.get("is_eligible"):
            continue
        if not donor.get("consent_given"):
            continue
        donor_bg = donor.get("blood_group")
        if donor_bg not in allowed_groups:
            continue

        is_nearby, dist_km, proximity_label = compute_location_score(
            req_location=req_location,
            req_lat=req_lat,
            req_lng=req_lng,
            donor_location=donor.get("location_name", ""),
            donor_lat=donor.get("latitude"),
            donor_lng=donor.get("longitude"),
            max_radius_km=radius_km,
        )
        if not is_nearby:
            continue

        exact_match = donor_bg == blood_group
        matches.append(
            {
                "id": donor["id"],
                "name": donor["name"],
                "mobile": donor["mobile"],
                "email": donor["email"],
                "blood_group": donor_bg,
                "match_type": "Exact Match" if exact_match else "Compatible Group",
                "exact_match": exact_match,
                "location_name": donor["location_name"],
                "distance_km": dist_km,
                "proximity_label": proximity_label,
                "disease_summary": donor.get("disease_summary", "None / Healthy"),
                "consent_given": bool(donor.get("consent_given")),
                "donation_count": donor.get("donation_count", 0),
            }
        )

    matches.sort(
        key=lambda d: (
            0 if d["exact_match"] else 1,
            d["distance_km"] if d["distance_km"] is not None else 9999.0,
            d["name"].lower(),
        )
    )
    return matches


def rank_matching_blood_banks(
    blood_banks: list[dict],
    blood_group: str,
    req_location: str,
    req_lat=None,
    req_lng=None,
    radius_km: float = 50.0,
    include_compatible: bool = True,
) -> list[dict]:
    """Filter and sort connected blood banks with available stock near the request location."""
    if blood_group not in BLOOD_GROUPS:
        return []

    allowed_groups = (
        COMPATIBLE_DONORS[blood_group] if include_compatible else [blood_group]
    )

    matches = []
    for bank in blood_banks:
        inventory = bank.get("inventory") or {}
        exact_units = int(inventory.get(blood_group, 0) or 0)

        compatible_stock = {}
        for grp in allowed_groups:
            units = int(inventory.get(grp, 0) or 0)
            if units > 0:
                compatible_stock[grp] = units

        if not compatible_stock:
            continue

        is_nearby, dist_km, proximity_label = compute_location_score(
            req_location=req_location,
            req_lat=req_lat,
            req_lng=req_lng,
            donor_location=bank.get("location_name", ""),
            donor_lat=bank.get("latitude"),
            donor_lng=bank.get("longitude"),
            max_radius_km=radius_km,
        )
        if not is_nearby:
            continue

        matches.append(
            {
                "id": bank["id"],
                "name": bank["name"],
                "phone": bank["phone"],
                "email": bank.get("email", ""),
                "address": bank.get("address", ""),
                "location_name": bank["location_name"],
                "hours": bank.get("hours", "24x7 Open"),
                "verified": bool(bank.get("verified", True)),
                "exact_units": exact_units,
                "compatible_stock": compatible_stock,
                "total_matching_units": sum(compatible_stock.values()),
                "inventory": inventory,
                "distance_km": dist_km,
                "proximity_label": proximity_label,
            }
        )

    matches.sort(
        key=lambda b: (
            0 if b["exact_units"] > 0 else 1,
            b["distance_km"] if b["distance_km"] is not None else 9999.0,
            -b["total_matching_units"],
            b["name"].lower(),
        )
    )
    return matches
