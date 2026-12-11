from functools import wraps
from flask import jsonify
from flask_jwt_extended import verify_jwt_in_request, get_jwt, get_jwt_identity
from database.db import get_db_connection


def role_required(required_role):

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            user_role = claims.get("role")

            if user_role != required_role:
                return jsonify({
                    "error": "Access denied. Insufficient permissions."
                }), 403

            connection = get_db_connection()
            try:
                user = connection.execute(
                    "SELECT is_active FROM users WHERE id = ?",
                    (get_jwt_identity(),)
                ).fetchone()
            finally:
                connection.close()

            if not user or not user["is_active"]:
                return jsonify({
                    "error": "Account is inactive or not found."
                }), 403

            return func(*args, **kwargs)
        
        return wrapper

    return decorator
