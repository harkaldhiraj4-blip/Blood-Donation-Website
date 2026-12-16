"""PulseConnect — Full-stack Blood Donation & Blood Bank Platform."""

import json
import os
import re
from datetime import datetime, timezone
from flask import Flask, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from db import (
    DEFAULT_DB_PATH,
    get_connection,
    init_db,
    serialize_blood_bank,
    serialize_donor,
    serialize_request,
)
from matching import (
    ALL_SCREENING_CONDITIONS,
    BLOOD_GROUPS,
    KNOWN_LOCATIONS,
    evaluate_eligibility,
    rank_matching_blood_banks,
    rank_matching_donors,
    resolve_coordinates,
)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_mobile(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def _parse_conditions(raw) -> list[str]:
    if isinstance(raw, list):
        cleaned = [str(c).strip() for c in raw if str(c).strip()]
        return cleaned or ["None / Healthy"]
    return ["None / Healthy"]


def create_app(db_path: str | None = None, seed: bool = True) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "pulseconnect-dev-secret-key-2026")
    app.config["DB_PATH"] = db_path or DEFAULT_DB_PATH

    init_db(app.config["DB_PATH"], seed=seed)

    def db_conn():
        return get_connection(app.config["DB_PATH"])

    @app.route("/")
    def index():
        return render_template(
            "index.html",
            blood_groups=BLOOD_GROUPS,
            screening_conditions=ALL_SCREENING_CONDITIONS,
            known_locations=sorted([k.title() for k in KNOWN_LOCATIONS.keys()]),
        )

    @app.route("/api/stats", methods=["GET"])
    def get_stats():
        conn = db_conn()
        try:
            total_donors = conn.execute("SELECT COUNT(*) FROM donors").fetchone()[0]
            active_donors = conn.execute(
                "SELECT COUNT(*) FROM donors WHERE is_available = 1 AND is_eligible = 1 AND consent_given = 1"
            ).fetchone()[0]
            total_banks = conn.execute("SELECT COUNT(*) FROM blood_banks").fetchone()[0]
            open_requests = conn.execute(
                "SELECT COUNT(*) FROM blood_requests WHERE status = 'Open'"
            ).fetchone()[0]

            bank_rows = conn.execute("SELECT inventory FROM blood_banks").fetchall()
            total_units = sum(
                sum(int(v or 0) for v in json.loads(r["inventory"] or "{}").values())
                for r in bank_rows
            )
            return jsonify(
                {
                    "total_donors": total_donors,
                    "active_donors": active_donors,
                    "connected_blood_banks": total_banks,
                    "total_bank_units": total_units,
                    "open_requests": open_requests,
                }
            )
        finally:
            conn.close()

    @app.route("/api/db/status", methods=["GET"])
    def get_db_status():
        conn = db_conn()
        try:
            donors_count = conn.execute("SELECT COUNT(*) FROM donors").fetchone()[0]
            banks_count = conn.execute("SELECT COUNT(*) FROM blood_banks").fetchone()[0]
            requests_count = conn.execute("SELECT COUNT(*) FROM blood_requests").fetchone()[0]
            return jsonify(
                {
                    "connected": True,
                    "engine": "SQLite3",
                    "database_file": os.path.basename(app.config["DB_PATH"]),
                    "tables": {
                        "donors": donors_count,
                        "blood_banks": banks_count,
                        "blood_requests": requests_count,
                    },
                }
            )
        finally:
            conn.close()

    @app.route("/api/db/export", methods=["GET"])
    def export_db_snapshot():
        conn = db_conn()
        try:
            donors = [serialize_donor(r) for r in conn.execute("SELECT * FROM donors ORDER BY id DESC").fetchall()]
            banks = [serialize_blood_bank(r) for r in conn.execute("SELECT * FROM blood_banks ORDER BY id DESC").fetchall()]
            requests_list = [serialize_request(r) for r in conn.execute("SELECT * FROM blood_requests ORDER BY id DESC").fetchall()]
            return jsonify(
                {
                    "database": os.path.basename(app.config["DB_PATH"]),
                    "donors": donors,
                    "blood_banks": banks,
                    "blood_requests": requests_list,
                }
            )
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Authentication & Voluntary Donor Card Endpoints
    # ------------------------------------------------------------------

    @app.route("/api/auth/register", methods=["POST"])
    def register_donor():
        payload = request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        mobile = _clean_mobile(payload.get("mobile") or "")
        email = (payload.get("email") or "").strip().lower()
        password = payload.get("password") or ""
        blood_group = (payload.get("blood_group") or "").strip().upper()
        location_name = (payload.get("location_name") or "").strip()
        consent_given = bool(payload.get("consent_given"))
        conditions = _parse_conditions(payload.get("disease_conditions"))
        disease_notes = (payload.get("disease_notes") or "").strip()

        if not name or not mobile or not email or not password or not location_name:
            return jsonify({"error": "Name, mobile, email, password, and location are required."}), 400
        if not EMAIL_REGEX.match(email):
            return jsonify({"error": "Please provide a valid email address."}), 400
        if len(password) < 6:
            return jsonify({"error": "Password must be at least 6 characters."}), 400
        if blood_group not in BLOOD_GROUPS:
            return jsonify({"error": "Please select a valid blood group."}), 400
        if not consent_given:
            return jsonify({"error": "Voluntary donation consent is required to register."}), 400

        lat, lng = resolve_coordinates(
            location_name, payload.get("latitude"), payload.get("longitude")
        )
        eligible, eligibility_note = evaluate_eligibility(consent_given, conditions)
        now = datetime.now(timezone.utc).isoformat()

        conn = db_conn()
        try:
            existing = conn.execute(
                "SELECT id FROM donors WHERE email = ?", (email,)
            ).fetchone()
            if existing:
                return jsonify({"error": "An account with this email already exists. Please sign in."}), 409

            cur = conn.execute(
                """
                INSERT INTO donors (
                    name, mobile, email, password_hash, blood_group,
                    location_name, latitude, longitude, consent_given,
                    consent_timestamp, disease_conditions, disease_notes,
                    is_eligible, eligibility_note, is_available,
                    donation_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    name,
                    mobile,
                    email,
                    generate_password_hash(password),
                    blood_group,
                    location_name,
                    lat,
                    lng,
                    1,
                    now,
                    json.dumps(conditions),
                    disease_notes,
                    1 if eligible else 0,
                    eligibility_note,
                    1 if eligible else 0,
                    now,
                ),
            )
            conn.commit()
            donor_id = cur.lastrowid
            row = conn.execute("SELECT * FROM donors WHERE id = ?", (donor_id,)).fetchone()
            session["donor_id"] = donor_id
            return jsonify({"donor": serialize_donor(row, include_private=True)}), 201
        finally:
            conn.close()

    @app.route("/api/auth/login", methods=["POST"])
    def login_donor():
        payload = request.get_json(silent=True) or {}
        email = (payload.get("email") or "").strip().lower()
        password = payload.get("password") or ""

        if not email or not password:
            return jsonify({"error": "Email and password are required."}), 400

        conn = db_conn()
        try:
            row = conn.execute("SELECT * FROM donors WHERE email = ?", (email,)).fetchone()
            if not row or not check_password_hash(row["password_hash"], password):
                return jsonify({"error": "Invalid email or password."}), 401

            session["donor_id"] = row["id"]
            return jsonify({"donor": serialize_donor(row, include_private=True)})
        finally:
            conn.close()

    @app.route("/api/auth/logout", methods=["POST"])
    def logout_donor():
        session.pop("donor_id", None)
        return jsonify({"ok": True})

    @app.route("/api/auth/me", methods=["GET"])
    def current_donor():
        donor_id = session.get("donor_id")
        if not donor_id:
            return jsonify({"donor": None})
        conn = db_conn()
        try:
            row = conn.execute("SELECT * FROM donors WHERE id = ?", (donor_id,)).fetchone()
            if not row:
                session.pop("donor_id", None)
                return jsonify({"donor": None})
            return jsonify({"donor": serialize_donor(row, include_private=True)})
        finally:
            conn.close()

    @app.route("/api/donor/profile", methods=["PUT"])
    def update_donor_profile():
        donor_id = session.get("donor_id")
        if not donor_id:
            return jsonify({"error": "Please sign in to update your Donor Card."}), 401

        payload = request.get_json(silent=True) or {}
        conn = db_conn()
        try:
            existing = conn.execute("SELECT * FROM donors WHERE id = ?", (donor_id,)).fetchone()
            if not existing:
                return jsonify({"error": "Donor account not found."}), 404

            name = (payload.get("name") or existing["name"]).strip()
            mobile = _clean_mobile(payload.get("mobile") or existing["mobile"])
            blood_group = (payload.get("blood_group") or existing["blood_group"]).strip().upper()
            location_name = (payload.get("location_name") or existing["location_name"]).strip()
            if blood_group not in BLOOD_GROUPS:
                return jsonify({"error": "Invalid blood group."}), 400

            consent_given = (
                bool(payload["consent_given"])
                if "consent_given" in payload
                else bool(existing["consent_given"])
            )
            conditions = (
                _parse_conditions(payload["disease_conditions"])
                if "disease_conditions" in payload
                else json.loads(existing["disease_conditions"] or '["None / Healthy"]')
            )
            disease_notes = (
                (payload.get("disease_notes") or "").strip()
                if "disease_notes" in payload
                else existing["disease_notes"]
            )
            is_available = (
                bool(payload["is_available"])
                if "is_available" in payload
                else bool(existing["is_available"])
            )

            lat, lng = resolve_coordinates(
                location_name, payload.get("latitude"), payload.get("longitude")
            )
            eligible, eligibility_note = evaluate_eligibility(consent_given, conditions)
            consent_ts = existing["consent_timestamp"] or (
                datetime.now(timezone.utc).isoformat() if consent_given else None
            )

            conn.execute(
                """
                UPDATE donors
                SET name = ?, mobile = ?, blood_group = ?, location_name = ?,
                    latitude = ?, longitude = ?, consent_given = ?, consent_timestamp = ?,
                    disease_conditions = ?, disease_notes = ?, is_eligible = ?,
                    eligibility_note = ?, is_available = ?
                WHERE id = ?
                """,
                (
                    name,
                    mobile,
                    blood_group,
                    location_name,
                    lat,
                    lng,
                    1 if consent_given else 0,
                    consent_ts,
                    json.dumps(conditions),
                    disease_notes,
                    1 if eligible else 0,
                    eligibility_note,
                    1 if (is_available and eligible) else 0,
                    donor_id,
                ),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM donors WHERE id = ?", (donor_id,)).fetchone()
            return jsonify({"donor": serialize_donor(updated, include_private=True)})
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Automatic Nearby Donor + Connected Blood Bank Matching
    # ------------------------------------------------------------------

    @app.route("/api/donors/nearby", methods=["GET"])
    def find_nearby_matches():
        blood_group = (request.args.get("blood_group") or "").strip().upper()
        location_name = (request.args.get("location") or "").strip()
        radius_km = request.args.get("radius_km", default=35.0, type=float)
        include_compatible = request.args.get("include_compatible", default="true").lower() != "false"
        lat, lng = resolve_coordinates(
            location_name, request.args.get("lat"), request.args.get("lng")
        )

        if blood_group not in BLOOD_GROUPS:
            return jsonify({"error": "Valid blood_group is required."}), 400

        conn = db_conn()
        try:
            donor_rows = conn.execute("SELECT * FROM donors").fetchall()
            donors = [serialize_donor(r) for r in donor_rows]
            matched_donors = rank_matching_donors(
                donors=donors,
                blood_group=blood_group,
                req_location=location_name,
                req_lat=lat,
                req_lng=lng,
                radius_km=max(1.0, min(radius_km or 35.0, 500.0)),
                include_compatible=include_compatible,
            )

            bank_rows = conn.execute("SELECT * FROM blood_banks").fetchall()
            banks = [serialize_blood_bank(r) for r in bank_rows]
            matched_banks = rank_matching_blood_banks(
                blood_banks=banks,
                blood_group=blood_group,
                req_location=location_name,
                req_lat=lat,
                req_lng=lng,
                radius_km=max(1.0, min(radius_km or 35.0, 500.0)),
                include_compatible=include_compatible,
            )

            return jsonify(
                {
                    "blood_group": blood_group,
                    "location_name": location_name,
                    "coordinates_resolved": lat is not None and lng is not None,
                    "radius_km": radius_km,
                    "matched_donors": matched_donors,
                    "matched_blood_banks": matched_banks,
                }
            )
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Patient & Hospital Blood Request Card Endpoints
    # ------------------------------------------------------------------

    @app.route("/api/requests", methods=["GET", "POST"])
    def handle_requests():
        conn = db_conn()
        try:
            if request.method == "GET":
                rows = conn.execute(
                    "SELECT * FROM blood_requests ORDER BY CASE WHEN status = 'Open' THEN 0 ELSE 1 END, id DESC"
                ).fetchall()
                donor_rows = conn.execute("SELECT * FROM donors").fetchall()
                donors = [serialize_donor(r) for r in donor_rows]
                bank_rows = conn.execute("SELECT * FROM blood_banks").fetchall()
                banks = [serialize_blood_bank(r) for r in bank_rows]

                results = []
                for row in rows:
                    item = serialize_request(row)
                    matched_d = rank_matching_donors(
                        donors,
                        item["blood_group"],
                        item["location_name"],
                        item["latitude"],
                        item["longitude"],
                        radius_km=35.0,
                    )
                    matched_b = rank_matching_blood_banks(
                        banks,
                        item["blood_group"],
                        item["location_name"],
                        item["latitude"],
                        item["longitude"],
                        radius_km=35.0,
                    )
                    item["matched_donor_count"] = len(matched_d)
                    item["matched_bank_count"] = len(matched_b)
                    results.append(item)
                return jsonify({"requests": results})

            payload = request.get_json(silent=True) or {}
            requester_type = (payload.get("requester_type") or "Patient").strip()
            if requester_type not in ("Patient", "Hospital"):
                requester_type = "Patient"

            patient_name = (payload.get("patient_name") or "").strip()
            hospital_name = (payload.get("hospital_name") or "").strip()
            contact_mobile = _clean_mobile(payload.get("contact_mobile") or "")
            blood_group = (payload.get("blood_group") or "").strip().upper()
            location_name = (payload.get("location_name") or "").strip()
            urgency = (payload.get("urgency") or "Urgent").strip()
            notes = (payload.get("notes") or "").strip()
            radius_km = float(payload.get("radius_km") or 35.0)
            include_compatible = bool(payload.get("include_compatible", True))

            try:
                units_needed = max(1, min(int(payload.get("units_needed") or 1), 20))
            except (TypeError, ValueError):
                units_needed = 1

            if not patient_name or not location_name or blood_group not in BLOOD_GROUPS:
                return (
                    jsonify(
                        {
                            "error": "Patient name, location, and a valid blood group are required."
                        }
                    ),
                    400,
                )

            lat, lng = resolve_coordinates(
                location_name, payload.get("latitude"), payload.get("longitude")
            )
            now = datetime.now(timezone.utc).isoformat()

            cur = conn.execute(
                """
                INSERT INTO blood_requests (
                    requester_type, patient_name, hospital_name, contact_mobile,
                    blood_group, units_needed, urgency, location_name,
                    latitude, longitude, notes, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?)
                """,
                (
                    requester_type,
                    patient_name,
                    hospital_name,
                    contact_mobile,
                    blood_group,
                    units_needed,
                    urgency,
                    location_name,
                    lat,
                    lng,
                    notes,
                    now,
                ),
            )
            conn.commit()

            created_row = conn.execute(
                "SELECT * FROM blood_requests WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            donor_rows = conn.execute("SELECT * FROM donors").fetchall()
            donors = [serialize_donor(r) for r in donor_rows]
            bank_rows = conn.execute("SELECT * FROM blood_banks").fetchall()
            banks = [serialize_blood_bank(r) for r in bank_rows]

            matched_donors = rank_matching_donors(
                donors=donors,
                blood_group=blood_group,
                req_location=location_name,
                req_lat=lat,
                req_lng=lng,
                radius_km=radius_km,
                include_compatible=include_compatible,
            )
            matched_banks = rank_matching_blood_banks(
                blood_banks=banks,
                blood_group=blood_group,
                req_location=location_name,
                req_lat=lat,
                req_lng=lng,
                radius_km=radius_km,
                include_compatible=include_compatible,
            )

            return (
                jsonify(
                    {
                        "request": serialize_request(created_row),
                        "matched_donors": matched_donors,
                        "matched_blood_banks": matched_banks,
                    }
                ),
                201,
            )
        finally:
            conn.close()

    @app.route("/api/requests/<int:req_id>/status", methods=["PATCH"])
    def update_request_status(req_id: int):
        payload = request.get_json(silent=True) or {}
        status = (payload.get("status") or "").strip()
        if status not in ("Open", "Fulfilled"):
            return jsonify({"error": "Status must be 'Open' or 'Fulfilled'."}), 400

        conn = db_conn()
        try:
            row = conn.execute("SELECT * FROM blood_requests WHERE id = ?", (req_id,)).fetchone()
            if not row:
                return jsonify({"error": "Request not found."}), 404
            conn.execute("UPDATE blood_requests SET status = ? WHERE id = ?", (status, req_id))
            conn.commit()
            updated = conn.execute("SELECT * FROM blood_requests WHERE id = ?", (req_id,)).fetchone()
            return jsonify({"request": serialize_request(updated)})
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Connected Blood Banks Network & Live Inventory Endpoints
    # ------------------------------------------------------------------

    @app.route("/api/blood-banks", methods=["GET", "POST"])
    def handle_blood_banks():
        conn = db_conn()
        try:
            if request.method == "GET":
                rows = conn.execute("SELECT * FROM blood_banks ORDER BY name ASC").fetchall()
                return jsonify({"blood_banks": [serialize_blood_bank(r) for r in rows]})

            payload = request.get_json(silent=True) or {}
            name = (payload.get("name") or "").strip()
            phone = _clean_mobile(payload.get("phone") or "")
            email = (payload.get("email") or "").strip()
            address = (payload.get("address") or "").strip()
            location_name = (payload.get("location_name") or "").strip()
            hours = (payload.get("hours") or "24x7 Open").strip()
            raw_inv = payload.get("inventory") or {}

            if not name or not phone or not location_name:
                return (
                    jsonify({"error": "Blood bank name, phone, and area location are required."}),
                    400,
                )

            clean_inv = {
                bg: max(0, int(raw_inv.get(bg, 0) or 0))
                for bg in BLOOD_GROUPS
            }
            lat, lng = resolve_coordinates(
                location_name, payload.get("latitude"), payload.get("longitude")
            )
            now = datetime.now(timezone.utc).isoformat()

            cur = conn.execute(
                """
                INSERT INTO blood_banks (
                    name, phone, email, address, location_name,
                    latitude, longitude, hours, verified, inventory, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    name,
                    phone,
                    email,
                    address,
                    location_name,
                    lat,
                    lng,
                    hours,
                    json.dumps(clean_inv),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM blood_banks WHERE id = ?", (cur.lastrowid,)).fetchone()
            return jsonify({"blood_bank": serialize_blood_bank(row)}), 201
        finally:
            conn.close()

    @app.route("/api/blood-banks/<int:bank_id>/inventory", methods=["PATCH"])
    def update_blood_bank_inventory(bank_id: int):
        payload = request.get_json(silent=True) or {}
        conn = db_conn()
        try:
            row = conn.execute("SELECT * FROM blood_banks WHERE id = ?", (bank_id,)).fetchone()
            if not row:
                return jsonify({"error": "Blood bank not found."}), 404

            inventory = json.loads(row["inventory"] or "{}")

            if "reserve_group" in payload:
                grp = (payload.get("reserve_group") or "").strip().upper()
                units = max(1, int(payload.get("units") or 1))
                if grp not in BLOOD_GROUPS:
                    return jsonify({"error": "Invalid blood group."}), 400
                available = int(inventory.get(grp, 0) or 0)
                if available < units:
                    return jsonify({"error": f"Insufficient {grp} units available at this bank."}), 400
                inventory[grp] = available - units
            elif "inventory" in payload and isinstance(payload["inventory"], dict):
                for bg in BLOOD_GROUPS:
                    if bg in payload["inventory"]:
                        inventory[bg] = max(0, int(payload["inventory"][bg] or 0))
            else:
                return jsonify({"error": "Provide 'inventory' or 'reserve_group'."}), 400

            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "UPDATE blood_banks SET inventory = ?, updated_at = ? WHERE id = ?",
                (json.dumps(inventory), now, bank_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM blood_banks WHERE id = ?", (bank_id,)).fetchone()
            return jsonify({"blood_bank": serialize_blood_bank(updated)})
        finally:
            conn.close()

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    host = "0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1"
    debug = not bool(os.environ.get("RENDER"))
    app.run(host=host, port=port, debug=debug)
