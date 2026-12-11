from flask import Flask, jsonify, send_from_directory
from flask_jwt_extended import JWTManager
from flask_cors import CORS
from dotenv import load_dotenv
from redis import Redis

from pathlib import Path
import os

from routes.auth import auth_bp
from routes.admin import admin_bp
from routes.examiner import examiner_bp
from routes.students import student_bp


# Load environment variables from project root
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


app = Flask(__name__, static_folder=str(ROOT_DIR / "frontend"), static_url_path="/frontend")

# JWT Configuration
app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY")
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = 7200

# Initialize extensions
jwt = JWTManager(app)

CORS(app)

# Redis Configuration
redis_url = os.getenv("UPSTASH_REDIS_URL")

if not redis_url:
    raise ValueError("UPSTASH_REDIS_URL is missing from .env")

redis_client = Redis.from_url(
    redis_url,
    decode_responses=True,
    socket_connect_timeout=5,
    socket_timeout=5
)

app.extensions["redis"] = redis_client

# Registered blueprints
app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(examiner_bp)
app.register_blueprint(student_bp)


@app.route("/")
def home():
    return send_from_directory(app.static_folder, "index.html")


# test redis connection
@app.route("/api/health/redis")
def redis_health():
    try:
        redis_client.ping()

        return jsonify({
            "status": "connected",
            "message": "Upstash Redis is working"
        }), 200

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": "Redis connection failed"
        }), 503


if __name__ == "__main__":
    app.run(debug=True)
