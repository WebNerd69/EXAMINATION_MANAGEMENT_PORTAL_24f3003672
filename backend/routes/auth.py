from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    create_access_token,
    jwt_required,
    get_jwt_identity,
    get_jwt
)
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
# databasse conection
from database.db import get_db_connection

# flask auth blueprioint
auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# student auth
#register
@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON data"}), 400

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not name or not email or not password:
        return jsonify({
            "error": "Name, email and password are required"
        }), 400

    if len(password) < 8:
        return jsonify({
            "error": "Password must contain at least 8 characters"
        }), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({
            "error": "Invalid email address"
        }), 400

    # generate password hash
    password_hash = generate_password_hash(password)
     
    connection = get_db_connection()

    try:
        cursor = connection.execute(
            """
            INSERT INTO users (name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            (name, email, password_hash, "student")
        )

        connection.commit()

        user = connection.execute(
            """
               SELECT id, name FROM users where email = ?
            """,
            (email,)
        ).fetchone()

        return jsonify({
            "message": "Student registered successfully",
            "user": {
               "id": user["id"],
               "name": user["name"],
               "email": email,
               "role": "student"
            }
        }), 201

    except sqlite3.IntegrityError:
        return jsonify({
            "error": "Email is already registered"
        }), 409

    finally:
        connection.close()

# user login

@auth_bp.route("/login", methods=["POST"])
def login():

    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON data"}), 400

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({
            "error": "Email and password are required"
        }), 400

    connection = get_db_connection()

    try:
        user = connection.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()

    finally:
        connection.close()

    if not user or not check_password_hash(
        user["password_hash"], password
    ):
        return jsonify({
            "error": "Invalid email or password"
        }), 401

    if not user["is_active"]:
        return jsonify({
            "error": "Your account has been deactivated"
        }), 403

    # Generate JWT
    access_token = create_access_token(
        identity=str(user["id"]),
        additional_claims={
            "role": user["role"]
        }
    )

    return jsonify({
        "message": "Login successful",
        "access_token": access_token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"]
        }
    }), 200

# getting loggedin user

@auth_bp.route("/me", methods=["GET"])
@jwt_required()
def get_current_user():

    user_id = get_jwt_identity()

    connection = get_db_connection()

    try:
        user = connection.execute(
            """
            SELECT id, name, email, role, phone, is_active
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

    finally:
        connection.close()

    if not user:
        return jsonify({"error": "User not found"}), 404

    if not user["is_active"]:
        return jsonify({"error": "Account is deactivated"}), 403

    return jsonify({
        "user": dict(user)
    }), 200