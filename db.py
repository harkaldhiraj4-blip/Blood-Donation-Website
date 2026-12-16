"""SQLite database initialization, seeding, and data access helpers."""

import json
import os
import sqlite3
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash

from matching import evaluate_eligibility, resolve_coordinates

DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "blood_platform.db")


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row_factory enabled."""
    conn = sqlite3.connect(db_path or DEFAULT_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str | None = None, seed: bool = True) -> None:
    """Create tables if needed and optionally seed sample donors and requests."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS donors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                mobile TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                blood_group TEXT NOT NULL,
                location_name TEXT NOT NULL,
                latitude REAL,
                longitude REAL,
                consent_given INTEGER NOT NULL DEFAULT 0,
                consent_timestamp TEXT,
                disease_conditions TEXT NOT NULL DEFAULT '["None / Healthy"]',
                disease_notes TEXT NOT NULL DEFAULT '',
                is_eligible INTEGER NOT NULL DEFAULT 1,
                eligibility_note TEXT NOT NULL DEFAULT 'Eligible to donate.',
                is_available INTEGER NOT NULL DEFAULT 1,
                donation_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS blood_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                requester_type TEXT NOT NULL DEFAULT 'Patient',
                patient_name TEXT NOT NULL,
                hospital_name TEXT NOT NULL DEFAULT '',
                contact_mobile TEXT NOT NULL DEFAULT '',
                blood_group TEXT NOT NULL,
                units_needed INTEGER NOT NULL DEFAULT 1,
                urgency TEXT NOT NULL DEFAULT 'Urgent',
                location_name TEXT NOT NULL,
                latitude REAL,
                longitude REAL,
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Open',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS blood_banks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                location_name TEXT NOT NULL,
                latitude REAL,
                longitude REAL,
                hours TEXT NOT NULL DEFAULT '24x7 Open',
                verified INTEGER NOT NULL DEFAULT 1,
                inventory TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
        if seed:
            seed_sample_data(conn)
    finally:
        conn.close()


def serialize_donor(row: sqlite3.Row, include_private: bool = False) -> dict:
    """Convert a donor DB row into a JSON-serializable dict."""
    conditions = json.loads(row["disease_conditions"] or '["None / Healthy"]')
    disease_summary = ", ".join(conditions) if conditions else "None / Healthy"
    if row["disease_notes"]:
        disease_summary = f"{disease_summary} ({row['disease_notes']})"

    data = {
        "id": row["id"],
        "name": row["name"],
        "mobile": row["mobile"],
        "email": row["email"],
        "blood_group": row["blood_group"],
        "location_name": row["location_name"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "consent_given": bool(row["consent_given"]),
        "consent_timestamp": row["consent_timestamp"],
        "disease_conditions": conditions,
        "disease_notes": row["disease_notes"],
        "disease_summary": disease_summary,
        "is_eligible": bool(row["is_eligible"]),
        "eligibility_note": row["eligibility_note"],
        "is_available": bool(row["is_available"]),
        "donation_count": row["donation_count"],
        "created_at": row["created_at"],
    }
    if not include_private:
        data.pop("consent_timestamp", None)
    return data


def serialize_request(row: sqlite3.Row) -> dict:
    """Convert a blood_request DB row into a JSON-serializable dict."""
    return {
        "id": row["id"],
        "requester_type": row["requester_type"],
        "patient_name": row["patient_name"],
        "hospital_name": row["hospital_name"],
        "contact_mobile": row["contact_mobile"],
        "blood_group": row["blood_group"],
        "units_needed": row["units_needed"],
        "urgency": row["urgency"],
        "location_name": row["location_name"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "notes": row["notes"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


def serialize_blood_bank(row: sqlite3.Row) -> dict:
    """Convert a blood_banks DB row into a JSON-serializable dict."""
    return {
        "id": row["id"],
        "name": row["name"],
        "phone": row["phone"],
        "email": row["email"],
        "address": row["address"],
        "location_name": row["location_name"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "hours": row["hours"],
        "verified": bool(row["verified"]),
        "inventory": json.loads(row["inventory"] or "{}"),
        "updated_at": row["updated_at"],
    }


def seed_sample_data(conn: sqlite3.Connection) -> None:
    """Populate initial voluntary donors, blood banks, and active requests if empty."""
    now = datetime.now(timezone.utc).isoformat()
    existing_donors = conn.execute("SELECT COUNT(*) FROM donors").fetchone()[0]
    if existing_donors == 0:
        sample_donors = [
            ("Aarav Sharma", "+91-98110-23401", "aarav.sharma@example.com", "O+", "Connaught Place, Delhi", ["None / Healthy"], "", True, 4),
            ("Priya Nair", "+91-98110-23402", "priya.nair@example.com", "A+", "South Extension, Delhi", ["None / Healthy"], "", True, 3),
            ("Rohan Verma", "+91-98110-23403", "rohan.verma@example.com", "O-", "Noida Sector 18", ["None / Healthy"], "Regular platelet & whole blood donor", True, 7),
            ("Meera Iyer", "+91-98110-23404", "meera.iyer@example.com", "B+", "Indiranagar, Bengaluru", ["None / Healthy"], "", True, 2),
            ("Karthik Rao", "+91-98110-23405", "karthik.rao@example.com", "O+", "Koramangala, Bengaluru", ["None / Healthy"], "Available evenings & weekends", True, 5),
            ("Sneha Kulkarni", "+91-98110-23406", "sneha.k@example.com", "AB+", "Whitefield, Bengaluru", ["Diabetes (Controlled)"], "Type 2 controlled by diet", True, 1),
            ("Vikram Desai", "+91-98110-23407", "vikram.desai@example.com", "A-", "Andheri West, Mumbai", ["None / Healthy"], "", True, 6),
            ("Ananya Joshi", "+91-98110-23408", "ananya.joshi@example.com", "B-", "Bandra West, Mumbai", ["None / Healthy"], "", True, 2),
            ("Kabir Malhotra", "+91-98110-23409", "kabir.m@example.com", "O+", "Downtown Central", ["None / Healthy"], "", True, 3),
            ("Neha Gupta", "+91-98110-23410", "neha.gupta@example.com", "A+", "Gurgaon Cyber City", ["None / Healthy"], "", True, 2),
        ]

        pw_hash = generate_password_hash("donor123")
        for name, mobile, email, bg, loc, conds, notes, avail, count in sample_donors:
            lat, lng = resolve_coordinates(loc)
            eligible, note = evaluate_eligibility(True, conds)
            conn.execute(
                """
                INSERT INTO donors (
                    name, mobile, email, password_hash, blood_group,
                    location_name, latitude, longitude, consent_given,
                    consent_timestamp, disease_conditions, disease_notes,
                    is_eligible, eligibility_note, is_available,
                    donation_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    mobile,
                    email,
                    pw_hash,
                    bg,
                    loc,
                    lat,
                    lng,
                    1,
                    now,
                    json.dumps(conds),
                    notes,
                    1 if eligible else 0,
                    note,
                    1 if avail else 0,
                    count,
                    now,
                ),
            )

        sample_requests = [
            (
                "Hospital",
                "Rahul Mehra",
                "City Care Trauma Hospital",
                "+91-99000-11220",
                "O+",
                2,
                "Critical",
                "Connaught Place, Delhi",
                "Emergency surgery unit requires 2 units of O+ blood.",
            ),
            (
                "Patient",
                "Lakshmi Menon",
                "St. John's Medical Center",
                "+91-99000-11221",
                "B+",
                1,
                "Urgent",
                "Koramangala, Bengaluru",
                "Scheduled transfusion tomorrow morning.",
            ),
        ]

        for r_type, p_name, h_name, c_mob, bg, units, urg, loc, notes in sample_requests:
            lat, lng = resolve_coordinates(loc)
            conn.execute(
                """
                INSERT INTO blood_requests (
                    requester_type, patient_name, hospital_name, contact_mobile,
                    blood_group, units_needed, urgency, location_name,
                    latitude, longitude, notes, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?)
                """,
                (r_type, p_name, h_name, c_mob, bg, units, urg, loc, lat, lng, notes, now),
            )

    existing_banks = conn.execute("SELECT COUNT(*) FROM blood_banks").fetchone()[0]
    if existing_banks == 0:
        sample_banks = [
            (
                "Red Cross Central Blood Bank",
                "+91-11-2371-6441",
                "central@redcrossblood.org",
                "1 Red Cross Road, Connaught Place",
                "Connaught Place, Delhi",
                "24x7 Open",
                {"O+": 18, "O-": 5, "A+": 12, "A-": 3, "B+": 14, "B-": 2, "AB+": 6, "AB-": 1},
            ),
            (
                "Lions Rotary Blood Center",
                "+91-11-4165-8800",
                "desk@lionsblooddelhi.org",
                "Block E, South Extension Part II",
                "South Extension, Delhi",
                "24x7 Open",
                {"O+": 10, "O-": 2, "A+": 9, "A-": 4, "B+": 11, "B-": 0, "AB+": 5, "AB-": 2},
            ),
            (
                "Bengaluru Lifeblood Bank",
                "+91-80-2553-9100",
                "support@blrlifeblood.org",
                "80 Feet Road, Koramangala 4th Block",
                "Koramangala, Bengaluru",
                "24x7 Open",
                {"O+": 15, "O-": 4, "A+": 8, "A-": 2, "B+": 16, "B-": 3, "AB+": 7, "AB-": 2},
            ),
            (
                "Indiranagar Medical Blood Bank",
                "+91-80-2528-7744",
                "bank@indiranagarhealth.org",
                "100 Feet Road, Indiranagar",
                "Indiranagar, Bengaluru",
                "7:00 AM - 11:00 PM",
                {"O+": 9, "O-": 1, "A+": 7, "A-": 0, "B+": 10, "B-": 2, "AB+": 3, "AB-": 1},
            ),
            (
                "Sahyadri Regional Blood Bank",
                "+91-22-2673-4500",
                "care@sahyadriblood.org",
                "Link Road, Andheri West",
                "Andheri West, Mumbai",
                "24x7 Open",
                {"O+": 14, "O-": 3, "A+": 11, "A-": 5, "B+": 9, "B-": 4, "AB+": 4, "AB-": 2},
            ),
            (
                "CityPulse Central Blood Bank",
                "+91-11-2301-9988",
                "hub@citypulsebank.org",
                "Civic Plaza Avenue, Downtown Central",
                "Downtown Central",
                "24x7 Open",
                {"O+": 20, "O-": 6, "A+": 15, "A-": 4, "B+": 13, "B-": 3, "AB+": 8, "AB-": 2},
            ),
        ]
        for name, phone, email, addr, loc, hours, inv in sample_banks:
            lat, lng = resolve_coordinates(loc)
            conn.execute(
                """
                INSERT INTO blood_banks (
                    name, phone, email, address, location_name,
                    latitude, longitude, hours, verified, inventory, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (name, phone, email, addr, loc, lat, lng, hours, json.dumps(inv), now),
            )

    conn.commit()
