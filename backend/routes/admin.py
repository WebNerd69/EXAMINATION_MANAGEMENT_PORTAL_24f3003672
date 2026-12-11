
from flask import Blueprint, request, jsonify
from werkzeug.security import generate_password_hash
import sqlite3

from database.db import get_db_connection
from utils.decorators import role_required
from utils.cache import cache_clear, cache_get, cache_key, cache_set
from utils.examination_lifecycle import get_examination_stage, today_iso

from datetime import datetime

admin_bp = Blueprint(
    "admin",
    __name__,
    url_prefix="/api/admin"
)



#  EXAMINER ROUTES

# create examiner


@admin_bp.route("/examiners", methods=["POST"])
@role_required("admin")
def create_examiner():

    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON data"}), 400

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    department = data.get("department", "").strip()
    designation = data.get("designation", "").strip()

    if not all([name, email, password, department]):
        return jsonify({
            "error": "Name, email, password and department are required"
        }), 400

    if len(password) < 8:
        return jsonify({
            "error": "Password must contain at least 8 characters"
        }), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({
            "error": "Invalid email address"
        }), 400

    password_hash = generate_password_hash(password)

    connection = get_db_connection()

    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT INTO users
            (name, email, password_hash, role)
            VALUES (?, ?, ?, 'examiner')
            """,
            (name, email, password_hash)
        )
        examiner_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO examiner_profiles
            (user_id, department, designation)
            VALUES (?, ?, ?)
            """,
            (examiner_id, department, designation)
        )
        connection.commit()
        cache_clear(['admin:examiners:*'])

        return jsonify({
            "message": "Examiner created successfully",
            "examiner": {
                "id": examiner_id,
                "name": name,
                "email": email,
                "role": "examiner",
                "department": department,
                "designation": designation
            }
        }), 201

    except sqlite3.IntegrityError:
        connection.rollback()

        return jsonify({
            "error": "An account with this email already exists"
        }), 409

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

# get examiners

@admin_bp.route("/examiners", methods=["GET"])
@role_required("admin")
def get_examiners():

    key = cache_key("admin:examiners:list", all=True)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        examiners = connection.execute(
            """
            SELECT
                u.id, u.name, u.email, u.phone, u.is_active, u.created_at, ep.department, ep.designation
            FROM users u
            LEFT JOIN examiner_profiles ep
                ON u.id = ep.user_id
            WHERE u.role = 'examiner'
            ORDER BY u.id DESC
            """
        ).fetchall()

        result = {
            "total": len(examiners),
            "examiners": [dict(examiner) for examiner in examiners]
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()

# get examiner using id

@admin_bp.route("/examiners/<int:examiner_id>", methods=["GET"])
@role_required("admin")
def get_examiner(examiner_id):

    key = cache_key("admin:examiners:detail", examiner_id=examiner_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        examiner = connection.execute(
            """
            SELECT
                u.id, u.name, u.email, u.phone, u.is_active, u.created_at, ep.department, ep.designation
            FROM users u
            LEFT JOIN examiner_profiles ep
                ON u.id = ep.user_id
            WHERE u.id = ? AND u.role = 'examiner'
            """,
            (examiner_id,)
        ).fetchone()

        if not examiner:
            return jsonify({
                "error": "Examiner not found"
            }), 404

        result = {
            "examiner": dict(examiner)
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()

# update examiner details

@admin_bp.route("/examiners/<int:examiner_id>", methods=["PUT"])
@role_required("admin")
def update_examiner(examiner_id):

    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON data"}), 400

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    phone = data.get("phone")
    department = data.get("department", "").strip()
    designation = data.get("designation", "").strip()
    password = data.get("password")

    if not all([name, email, department]):
        return jsonify({
            "error": "Name, email and department are required"
        }), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "Invalid email address"}), 400

    if password and len(password) < 8:
        return jsonify({
            "error": "Password must contain at least 8 characters"
        }), 400

    connection = get_db_connection()

    try:
        examiner = connection.execute(
            """
            SELECT id FROM users
            WHERE id = ? AND role = 'examiner'
            """,
            (examiner_id,)
        ).fetchone()

        if not examiner:
            return jsonify({
                "error": "Examiner not found"
            }), 404

        connection.execute(
            """
            UPDATE users
            SET name = ?, email = ?, phone = ?
            WHERE id = ? AND role = 'examiner'
            """,
            (name, email, phone, examiner_id)
        )

        connection.execute(
            """
            UPDATE examiner_profiles
            SET department = ?, designation = ?
            WHERE user_id = ?
            """,
            (department, designation, examiner_id)
        )

        if password:
            password_hash = generate_password_hash(password)
            connection.execute(
                """
                UPDATE users
                SET password_hash = ?
                WHERE id = ?
                """,
                (password_hash, examiner_id)
            )
        connection.commit()
        cache_clear(['admin:examiners:*'])

        return jsonify({
            "message": "Examiner updated successfully"
        }), 200

    except sqlite3.IntegrityError:
        connection.rollback()

        return jsonify({
            "error": "Email already belongs to another account"
        }), 409

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# activate / deactivate examiner

@admin_bp.route(
    "/examiners/<int:examiner_id>/status",
    methods=["PATCH"]
)
@role_required("admin")
def update_examiner_status(examiner_id):

    data = request.get_json(silent=True)

    if not data or not isinstance(data.get("is_active"), bool):
        return jsonify({
            "error": "is_active must be true or false"
        }), 400

    is_active = int(data["is_active"])
    connection = get_db_connection()

    try:
        examiner = connection.execute(
            """
            SELECT id FROM users
            WHERE id = ? AND role = 'examiner'
            """,
            (examiner_id,)
        ).fetchone()

        if not examiner:
            return jsonify({
                "error": "Examiner not found"
            }), 404

        connection.execute(
            """
            UPDATE users
            SET is_active = ?
            WHERE id = ? AND role = 'examiner'
            """,
            (is_active, examiner_id)
        )

        connection.commit()
        cache_clear(['admin:examiners:*'])

        return jsonify({
            "message": (
                "Examiner activated successfully"
                if is_active else
                "Examiner deactivated successfully"
            ),
            "is_active": bool(is_active)
        }), 200

    finally:
        connection.close()



# COURSES ROUTE

# create course
@admin_bp.route("/courses", methods=["POST"])
@role_required("admin")
def create_course():

    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON data"}), 400

    course_code = data.get("course_code", "").strip().upper()
    course_name = data.get("course_name", "").strip()
    description = data.get("description", "").strip()

    if not course_code or not course_name:
        return jsonify({
            "error": "Course code and course name are required"
        }), 400

    connection = get_db_connection()

    try:
        cursor = connection.execute(
            """
            INSERT INTO courses
            (course_code, course_name, description)
            VALUES (?, ?, ?)
            """,
            (course_code, course_name, description)
        )

        connection.commit()
        cache_clear(['admin:courses:*', 'admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Course created successfully",
            "course": {
                "id": cursor.lastrowid,
                "course_code": course_code,
                "course_name": course_name,
                "description": description,
                "status": "active"
            }
        }), 201

    except sqlite3.IntegrityError:
        connection.rollback()

        return jsonify({
            "error": "Course code already exists"
        }), 409

    finally:
        connection.close()


# get all cources / search

@admin_bp.route("/courses", methods=["GET"])
@role_required("admin")
def get_courses():

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip().lower()

    key = cache_key("admin:courses:list", search=search, status=status)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    if status and status not in ["active", "inactive"]:
        return jsonify({
            "error": "Status must be active or inactive"
        }), 400

    query = "SELECT * FROM courses WHERE 1=1"
    params = []

    if search:
        query += """
            AND (
                course_code LIKE ?
                OR course_name LIKE ?
            )
        """
        params.extend([f"%{search}%", f"%{search}%"])

    if status:
        query += " AND status = ?"
        params.append(status)

    query += " ORDER BY id DESC"

    connection = get_db_connection()

    try:
        courses = connection.execute(
            query, params
        ).fetchall()

        result = {
            "total": len(courses),
            "courses": [dict(course) for course in courses]
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()

# get courses by id

@admin_bp.route("/courses/<int:course_id>", methods=["GET"])
@role_required("admin")
def get_course(course_id):

    key = cache_key("admin:courses:detail", course_id=course_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        course = connection.execute(
            """
            SELECT * FROM courses
            WHERE id = ?
            """,
            (course_id,)
        ).fetchone()

        if not course:
            return jsonify({
                "error": "Course not found"
            }), 404

        result = {
            "course": dict(course)
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# update course data

@admin_bp.route("/courses/<int:course_id>", methods=["PUT"])
@role_required("admin")
def update_course(course_id):

    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON data"}), 400

    course_code = data.get("course_code", "").strip().upper()
    course_name = data.get("course_name", "").strip()
    description = data.get("description", "").strip()
    status = data.get("status", "active").strip().lower()

    if not course_code or not course_name:
        return jsonify({
            "error": "Course code and course name are required"
        }), 400

    if status not in ["active", "inactive"]:
        return jsonify({
            "error": "Invalid course status"
        }), 400

    connection = get_db_connection()

    try:
        course = connection.execute(
            "SELECT id FROM courses WHERE id = ?",
            (course_id,)
        ).fetchone()

        if not course:
            return jsonify({
                "error": "Course not found"
            }), 404

        connection.execute(
            """
            UPDATE courses
            SET course_code = ?,
                course_name = ?,
                description = ?,
                status = ?
            WHERE id = ?
            """,
            (
                course_code,
                course_name,
                description,
                status,
                course_id
            )
        )

        connection.commit()
        cache_clear(['admin:courses:*', 'admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Course updated successfully"
        }), 200

    except sqlite3.IntegrityError:
        connection.rollback()

        return jsonify({
            "error": "Course code already exists"
        }), 409

    finally:
        connection.close()

# decativate courses using delete method

@admin_bp.route("/courses/<int:course_id>", methods=["DELETE"])
@role_required("admin")
def delete_course(course_id):

    connection = get_db_connection()

    try:
        course = connection.execute(
            """
            SELECT id, status
            FROM courses
            WHERE id = ?
            """,
            (course_id,)
        ).fetchone()

        if not course:
            return jsonify({
                "error": "Course not found"
            }), 404

        if course["status"] == "inactive":
            return jsonify({
                "message": "Course is already inactive"
            }), 200

        connection.execute(
            """
            UPDATE courses
            SET status = 'inactive'
            WHERE id = ?
            """,
            (course_id,)
        )

        connection.commit()
        cache_clear(['admin:courses:*', 'admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Course deactivated successfully"
        }), 200

    finally:
        connection.close()

# examination things

valid_exam_types = ["Viva","Practical","Project_demo","Assessment"]

valid_exam_statuses = ["draft","booking_open","slot_creation","closed","completed"]


def validate_dates(data):
    date_fields = [
        "slot_creation_start",
        "slot_creation_end",
        "slot_booking_start",
        "slot_booking_end"
    ]

    dates = {}

    for field in date_fields:
        value = data.get(field)

        if not value:
            return None, f"{field} is required."

        try:
            dates[field] = datetime.strptime(value, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return None, f"{field} must use YYYY-MM-DD format."

    if dates["slot_creation_start"] > dates["slot_creation_end"]:
        return None, "Slot creation start date must be before its end date."

    if dates["slot_booking_start"] > dates["slot_booking_end"]:
        return None, "Slot booking start date must be before its end date."

    if dates["slot_creation_end"] >= dates["slot_booking_start"]:
        return None, "Slot creation must end before student booking begins."

    return dates, None

# create exams
@admin_bp.route("/exams", methods=["POST"])
@role_required("admin")
def create_exam():
    data = request.get_json() or {}

    required_fields = [
        "course_id",
        "exam_name",
        "exam_type",
        "duration",
        "maximum_marks",
        "slot_creation_start",
        "slot_creation_end",
        "slot_booking_start",
        "slot_booking_end"
    ]

    for field in required_fields:
        if data.get(field) is None or data.get(field) == "":
            return jsonify({"error": f"{field} is required."}), 400

    try:
        course_id = int(data["course_id"])
        duration = int(data["duration"])
        maximum_marks = float(data["maximum_marks"])
    except (ValueError, TypeError):
        return jsonify({
            "error": "Course ID, duration and maximum marks must be valid numbers."
        }), 400

    if duration <= 0 or maximum_marks <= 0:
        return jsonify({
            "error": "Duration and maximum marks must be greater than zero."
        }), 400

    exam_type = data["exam_type"].capitalize()

    if exam_type not in valid_exam_types:
        return jsonify({
            "error": f"exam type must be one of: {', '.join(valid_exam_types)}"
        }), 400

    _, date_error = validate_dates(data)

    if date_error:
        return jsonify({"error": date_error}), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        course = cursor.execute(
            "SELECT id FROM courses WHERE id = ? AND status = 'active'",
            (course_id,)
        ).fetchone()

        if not course:
            return jsonify({
                "error": "Active course not found."
            }), 404

        cursor.execute(
            """
            INSERT INTO examinations (
                course_id,
                examination_name,
                examination_type,
                duration,
                maximum_marks,
                slot_creation_start,
                slot_creation_end,
                slot_booking_start,
                slot_booking_end,
                status,
                instructions
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)
            """,
            (
                course_id,
                data["exam_name"].strip(),
                exam_type,
                duration,
                maximum_marks,
                data["slot_creation_start"],
                data["slot_creation_end"],
                data["slot_booking_start"],
                data["slot_booking_end"],
                data.get("instructions", "").strip()
            )
        )

        exam_id = cursor.lastrowid
        connection.commit()
        cache_clear(['admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:rubrics:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "exam created successfully.",
            "exam_id": exam_id
        }), 201

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# get all / filtered exams
@admin_bp.route("/exams", methods=["GET"])
@role_required("admin")
def get_exams():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    course_id = request.args.get("course_id", "").strip()

    key = cache_key("admin:examinations:list", search=search, status=status, course_id=course_id, today=today_iso())
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    query = """
        SELECT
            examinations.*,
            courses.course_code,
            courses.course_name
        FROM examinations
        JOIN courses ON examinations.course_id = courses.id
        WHERE 1 = 1
    """

    params = []

    if search:
        query += """
            AND (
                examinations.examination_name LIKE ?
                OR courses.course_code LIKE ?
                OR courses.course_name LIKE ?
            )
        """
        term = f"%{search}%"
        params.extend([term, term, term])

    if status:
        if status not in valid_exam_statuses:
            return jsonify({"error": "Invalid examination status."}), 400

        query += " AND examinations.status = ?"
        params.append(status)

    if course_id:
        try:
            course_id = int(course_id)
        except ValueError:
            return jsonify({"error": "Invalid course ID."}), 400

        query += " AND examinations.course_id = ?"
        params.append(course_id)

    query += " ORDER BY examinations.id DESC"

    connection = get_db_connection()

    try:
        rows = connection.execute(query, params).fetchall()

        examinations = [dict(row) for row in rows]
        for exam in examinations:
            exam["lifecycle_stage"] = get_examination_stage(exam)

        result = {
            "total": len(rows),
            "examinations": examinations
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# get exam with id
@admin_bp.route("/exams/<int:exam_id>", methods=["GET"])
@role_required("admin")
def get_exam(exam_id):

    key = cache_key("admin:examinations:detail", exam_id=exam_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        exam = connection.execute(
            """
            SELECT
                examinations.*,
                courses.course_code,
                courses.course_name
            FROM examinations
            JOIN courses ON examinations.course_id = courses.id
            WHERE examinations.id = ?
            """,
            (exam_id,)
        ).fetchone()

        if not exam:
            return jsonify({"error": "exam not found."}), 404

        result = {
            "exam": dict(exam)
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# update exam
@admin_bp.route("/exams/<int:exam_id>", methods=["PUT"])
@role_required("admin")
def update_exam(exam_id):
    data = request.get_json() or {}

    required_fields = [
        "course_id",
        "exam_name",
        "exam_type",
        "duration",
        "maximum_marks",
        "slot_creation_start",
        "slot_creation_end",
        "slot_booking_start",
        "slot_booking_end"
    ]

    for field in required_fields:
        if data.get(field) is None or data.get(field) == "":
            return jsonify({"error": f"{field} is required."}), 400

    try:
        course_id = int(data["course_id"])
        duration = int(data["duration"])
        maximum_marks = float(data["maximum_marks"])
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid numeric values."}), 400

    if duration <= 0 or maximum_marks <= 0:
        return jsonify({
            "error": "Duration and maximum marks must be greater than zero."
        }), 400

    if data["exam_type"] not in valid_exam_types:
        return jsonify({"error": "Invalid exam type."}), 400

    _, date_error = validate_dates(data)

    if date_error:
        return jsonify({"error": date_error}), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        existing = cursor.execute(
            "SELECT id FROM examinations WHERE id = ?",
            (exam_id,)
        ).fetchone()

        if not existing:
            return jsonify({"error": "exam not found."}), 404

        course = cursor.execute(
            "SELECT id FROM courses WHERE id = ? AND status = 'active'",
            (course_id,)
        ).fetchone()

        if not course:
            return jsonify({"error": "Active course not found."}), 404

        cursor.execute(
            """
            UPDATE examinations
            SET
                course_id = ?,
                examination_name = ?,
                examination_type = ?,
                duration = ?,
                maximum_marks = ?,
                slot_creation_start = ?,
                slot_creation_end = ?,
                slot_booking_start = ?,
                slot_booking_end = ?,
                instructions = ?
            WHERE id = ?
            """,
            (
                course_id,
                data["exam_name"].strip(),
                data["exam_type"],
                duration,
                maximum_marks,
                data["slot_creation_start"],
                data["slot_creation_end"],
                data["slot_booking_start"],
                data["slot_booking_end"],
                data.get("instructions", "").strip(),
                exam_id
            )
        )

        connection.commit()
        cache_clear(['admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:rubrics:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "exam updated successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# change exam status
@admin_bp.route("/exams/<int:exam_id>/status", methods=["PATCH"])
@role_required("admin")
def update_exam_status(exam_id):
    data = request.get_json() or {}
    status = data.get("status")

    if status not in valid_exam_statuses:
        return jsonify({
            "error": f"Status must be one of: {', '.join(valid_exam_statuses)}"
        }), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        exam = cursor.execute(
            "SELECT status, slot_creation_start, slot_creation_end, slot_booking_start, slot_booking_end FROM examinations WHERE id = ?",
            (exam_id,)
        ).fetchone()

        if not exam:
            return jsonify({"error": "exam not found."}), 404

        current_status = exam["status"]
        today = today_iso()
        if current_status == "completed" and status != "completed":
            return jsonify({"error": "A completed examination cannot be reopened."}), 409
        if status == "draft" and current_status != "draft":
            return jsonify({"error": "An examination cannot return to draft."}), 409
        if status == "slot_creation" and (
            current_status in ("booking_open", "closed", "completed")
            or today > exam["slot_creation_end"]
        ):
            return jsonify({"error": "The slot creation period is no longer available."}), 409
        if status == "booking_open" and (
            today <= exam["slot_creation_end"]
            or today > exam["slot_booking_end"]
            or current_status == "completed"
        ):
            return jsonify({"error": "Booking can only be opened after slot creation ends and before booking closes."}), 409
        if current_status == "closed" and status not in ("closed", "booking_open", "completed"):
            return jsonify({"error": "A closed examination cannot return to slot creation."}), 409

        result = cursor.execute(
            """
            UPDATE examinations
            SET status = ?
            WHERE id = ?
            """,
            (status, exam_id)
        )

        connection.commit()
        cache_clear(['admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "exam status updated successfully.",
            "status": status,
            "lifecycle_stage": get_examination_stage({**dict(exam), "status": status}, today)
        }), 200

    finally:
        connection.close()


# delete exam
@admin_bp.route("/exams/<int:exam_id>", methods=["DELETE"])
@role_required("admin")
def delete_exam(exam_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        exam = cursor.execute(
            "SELECT status FROM examinations WHERE id = ?",
            (exam_id,)
        ).fetchone()

        if not exam:
            return jsonify({"error": "exam not found."}), 404

        if exam["status"] != "draft":
            return jsonify({
                "error": "Only draft exams can be deleted."
            }), 409

        cursor.execute(
            "DELETE FROM examinations WHERE id = ?",
            (exam_id,)
        )

        connection.commit()
        cache_clear(['admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:rubrics:*', 'admin:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Draft exam deleted successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

# EXAM RUBRICS

# create rubric
@admin_bp.route( "/examinations/<int:examination_id>/rubrics", methods=["POST"])
@role_required("admin")
def create_rubric(examination_id):
    data = request.get_json() or {}

    criterion_name = data.get("criterion_name", "").strip()
    description = data.get("description", "")

    if not criterion_name:
        return jsonify({"error": "Criterion name is required."}), 400

    try:
        maximum_marks = float(data.get("maximum_marks"))
        weightage = float(data.get("weightage"))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Maximum marks and weightage must be numbers."
        }), 400

    if maximum_marks <= 0:
        return jsonify({
            "error": "Maximum marks must be greater than zero."
        }), 400

    if weightage < 0 or weightage > 100:
        return jsonify({
            "error": "Weightage must be between 0 and 100."
        }), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        examination = cursor.execute(
            """
            SELECT maximum_marks FROM examinations WHERE id = ?
            """,
            (examination_id,)
        ).fetchone()

        if not examination:
            return jsonify({"error": "Examination not found."}), 404

        existing_totals = cursor.execute(
            """
            SELECT
                COALESCE(SUM(maximum_marks), 0) AS total_marks,
                COALESCE(SUM(weightage), 0) AS total_weightage
            FROM rubrics WHERE examination_id = ?
            """,
            (examination_id,)
        ).fetchone()

        if existing_totals["total_marks"] + maximum_marks > examination["maximum_marks"]:
            return jsonify({
                "error": "Total rubric marks cannot exceed examination maximum marks.",
                "remaining_marks": (
                    examination["maximum_marks"] -
                    existing_totals["total_marks"]
                )
            }), 400

        if existing_totals["total_weightage"] + weightage > 100:
            return jsonify({
                "error": "Total rubric weightage cannot exceed 100%.",
                "remaining_weightage": (
                    100 - existing_totals["total_weightage"]
                )
            }), 400

        cursor.execute(
            """
            INSERT INTO rubrics ( examination_id, criterion_name, maximum_marks, weightage, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                examination_id,
                criterion_name,
                maximum_marks,
                weightage,
                description.strip() if isinstance(description, str) else ""
            )
        )

        rubric_id = cursor.lastrowid
        connection.commit()
        cache_clear(['admin:rubrics:*', 'examiner:examinations:detail:*'])

        return jsonify({
            "message": "Rubric created successfully.",
            "rubric_id": rubric_id
        }), 201

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# get all rubrics
@admin_bp.route(
    "/examinations/<int:examination_id>/rubrics",
    methods=["GET"]
)
@role_required("admin")
def get_examination_rubrics(examination_id):
    key = cache_key("admin:rubrics:examination", examination_id=examination_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        examination = connection.execute(
            "SELECT id, examination_name, maximum_marks FROM examinations WHERE id = ?",
            (examination_id,)
        ).fetchone()

        if not examination:
            return jsonify({"error": "Examination not found."}), 404

        rubrics = connection.execute(
            """
            SELECT * FROM rubrics WHERE examination_id = ? ORDER BY id ASC
            """,
            (examination_id,)
        ).fetchall()

        total_marks = sum(row["maximum_marks"] for row in rubrics)
        total_weightage = sum(row["weightage"] for row in rubrics)

        result = {
            "examination": dict(examination),
            "total_rubrics": len(rubrics),
            "total_rubric_marks": total_marks,
            "total_weightage": total_weightage,
            "rubrics": [dict(row) for row in rubrics]
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# get rubric by id
@admin_bp.route("/rubrics/<int:rubric_id>", methods=["GET"])
@role_required("admin")
def get_rubric(rubric_id):
    key = cache_key("admin:rubrics:detail", rubric_id=rubric_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        rubric = connection.execute(
            """ 
            SELECT * FROM rubrics WHERE id = ?
            """,
            (rubric_id,)
        ).fetchone()

        if not rubric:
            return jsonify({"error": "Rubric not found."}), 404

        result = {"rubric": dict(rubric)}
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()

# update rubric

@admin_bp.route("/rubrics/<int:rubric_id>", methods=["PUT"])
@role_required("admin")
def update_rubric(rubric_id):
    data = request.get_json() or {}

    criterion_name = data.get("criterion_name", "").strip()
    description = data.get("description", "")

    if not criterion_name:
        return jsonify({"error": "Criterion name is required."}), 400

    try:
        maximum_marks = float(data.get("maximum_marks"))
        weightage = float(data.get("weightage"))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Maximum marks and weightage must be numbers."
        }), 400

    if maximum_marks <= 0:
        return jsonify({"error": "Maximum marks must be greater than zero."}), 400

    if weightage < 0 or weightage > 100:
        return jsonify({"error": "Weightage must be between 0 and 100."}), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        rubric = cursor.execute(
            """
            SELECT examination_id FROM rubrics WHERE id = ?
            """,
            (rubric_id,)
        ).fetchone()

        if not rubric:
            return jsonify({"error": "Rubric not found."}), 404

        examination_id = rubric["examination_id"]

        examination = cursor.execute(
            """
            SELECT maximum_marks FROM examinations WHERE id = ?
            """,
            (examination_id,)
        ).fetchone()

        totals = cursor.execute(
            """
            SELECT
                COALESCE(SUM(maximum_marks), 0) AS total_marks,
                COALESCE(SUM(weightage), 0) AS total_weightage
            FROM rubrics WHERE examination_id = ? AND id != ?
            """,
            (examination_id, rubric_id)
        ).fetchone()

        if totals["total_marks"] + maximum_marks > examination["maximum_marks"]:
            return jsonify({
                "error": "Total rubric marks cannot exceed examination maximum marks."
            }), 400

        if totals["total_weightage"] + weightage > 100:
            return jsonify({
                "error": "Total rubric weightage cannot exceed 100%."
            }), 400

        cursor.execute(
            """
            UPDATE rubrics
            SET criterion_name = ?, maximum_marks = ?, weightage = ?, description = ?
            WHERE id = ?
            """,
            (
                criterion_name,
                maximum_marks,
                weightage,
                description.strip() if isinstance(description, str) else "",
                rubric_id
            )
        )

        connection.commit()
        cache_clear(['admin:rubrics:*', 'examiner:examinations:detail:*'])

        return jsonify({
            "message": "Rubric updated successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# delete rubric
@admin_bp.route("/rubrics/<int:rubric_id>", methods=["DELETE"])
@role_required("admin")
def delete_rubric(rubric_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        rubric = cursor.execute(
            """
            SELECT id FROM rubrics WHERE id = ?
            """,
            (rubric_id,)
        ).fetchone()

        if not rubric:
            return jsonify({"error": "Rubric not found."}), 404

        # Prevent deletion if marks have already been recorded
        evaluation_scores = cursor.execute(
            """
            SELECT id FROM evaluation_scores WHERE rubric_id = ? LIMIT 1
            """,
            (rubric_id,)
        ).fetchone()

        if evaluation_scores:
            return jsonify({
                "error": "This rubric has evaluation records and cannot be deleted."
            }), 409

        cursor.execute(
            "DELETE FROM rubrics WHERE id = ?",
            (rubric_id,)
        )

        connection.commit()
        cache_clear(['admin:rubrics:*', 'examiner:examinations:detail:*'])

        return jsonify({
            "message": "Rubric deleted successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

# Examiner management

# assign examiner to exam
@admin_bp.route("/exam/<int:exam_id>/examiners",methods=["POST"])
@role_required("admin")
def assign_examiner(exam_id):
    data = request.get_json() or {}

    try:
        examiner_id = int(data.get("examiner_id"))
    except (ValueError, TypeError):
        return jsonify({"error": "A valid examiner_id is required."}), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        examination = cursor.execute(
            "SELECT id FROM examinations WHERE id = ?",
            (exam_id,)
        ).fetchone()

        if not examination:
            return jsonify({"error": "Examination not found."}), 404

        examiner = cursor.execute(
            """
            SELECT id, name, email
            FROM users
            WHERE id = ?
              AND role = 'examiner'
              AND is_active = 1
            """,
            (examiner_id,)
        ).fetchone()

        if not examiner:
            return jsonify({
                "error": "Active examiner not found."
            }), 404

        existing = cursor.execute(
            """
            SELECT id
            FROM examination_examiners
            WHERE examination_id = ? AND examiner_id = ?
            """,
            (exam_id, examiner_id)
        ).fetchone()

        if existing:
            return jsonify({
                "error": "This examiner is already assigned to this examination."
            }), 409

        cursor.execute(
            """
            INSERT INTO examination_examiners (
                examination_id,
                examiner_id
            )
            VALUES (?, ?)
            """,
            (exam_id, examiner_id)
        )

        connection.commit()
        cache_clear(['admin:examinations:examiners:*', 'admin:examiners:examinations:*', 'examiner:examinations:*'])

        return jsonify({
            "message": "Examiner assigned successfully.",
            "examination_id": exam_id,
            "examiner": dict(examiner)
        }), 201

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# view all assigned examiners
@admin_bp.route( "/examinations/<int:exam_id>/examiners", methods=["GET"])
@role_required("admin")
def get_assigned_examiners(exam_id):
    key = cache_key("admin:examinations:examiners", exam_id=exam_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        examination = connection.execute(
            """
            SELECT id, examination_name FROM examinations WHERE id = ?
            """,
            (exam_id,)
        ).fetchone()

        if not examination:
            return jsonify({"error": "Examination not found."}), 404

        examiners = connection.execute(
            """
            SELECT users.id, users.name, users.email, users.phone, users.is_active, examiner_profiles.department, examiner_profiles.designation
            FROM examination_examiners
            JOIN users
                ON examination_examiners.examiner_id = users.id
            LEFT JOIN examiner_profiles
                ON users.id = examiner_profiles.user_id
            WHERE examination_examiners.examination_id = ?
            ORDER BY users.name
            """,
            (exam_id,)
        ).fetchall()

        result = {
            "examination": dict(examination),
            "total_examiners": len(examiners),
            "examiners": [dict(row) for row in examiners]
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# exams assigned to examiners
@admin_bp.route( "/examiners/<int:examiner_id>/examinations", methods=["GET"]
)
@role_required("admin")
def get_examiner_exams(examiner_id):
    key = cache_key("admin:examiners:examinations", examiner_id=examiner_id)
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    connection = get_db_connection()

    try:
        examiner = connection.execute(
            """
            SELECT id, name, email FROM users WHERE id = ? AND role = 'examiner'
            """,
            (examiner_id,)
        ).fetchone()

        if not examiner:
            return jsonify({"error": "Examiner not found."}), 404

        examinations = connection.execute(
            """
            SELECT examinations.*, courses.course_code, courses.course_name
            FROM examination_examiners
            JOIN examinations
                ON examination_examiners.examination_id = examinations.id
            JOIN courses
                ON examinations.course_id = courses.id
            WHERE examination_examiners.examiner_id = ? ORDER BY examinations.id DESC
            """,
            (examiner_id,)
        ).fetchall()

        result = {
            "examiner": dict(examiner),
            "total_examinations": len(examinations),
            "examinations": [dict(row) for row in examinations]
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# Rremove examiner from exam
@admin_bp.route("/exams/<int:exam_id>/examiners/<int:examiner_id>",methods=["DELETE"])
@role_required("admin")
def remove_examiner_assignment(exam_id, examiner_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        assignment = cursor.execute(
            """
            SELECT id FROM examination_examiners WHERE examination_id = ? AND examiner_id = ?
            """,
            (exam_id, examiner_id)
        ).fetchone()

        if not assignment:
            return jsonify({
                "error": "Examiner assignment not found."
            }), 404

        # Do not remove an examiner who already has slots
        existing_slots = cursor.execute(
            """
            SELECT id FROM slots WHERE examination_id = ? AND examiner_id = ? LIMIT 1
            """,
            (exam_id, examiner_id)
        ).fetchone()

        if existing_slots:
            return jsonify({
                "error": "This examiner has already created slots. Reassign or manage those slots before removing the examiner."
            }), 409

        cursor.execute(
            """
            DELETE FROM examination_examiners WHERE examination_id = ? AND examiner_id = ?
            """,
            (exam_id, examiner_id)
        )

        connection.commit()
        cache_clear(['admin:examinations:examiners:*', 'admin:examiners:examinations:*', 'examiner:examinations:*'])

        return jsonify({
            "message": "Examiner removed from examination successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# STUDENTS THINGIES

# get all students

@admin_bp.route("/students", methods=["GET"])
@role_required("admin")
def get_students():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = """
        SELECT id, name, email, phone, is_active, created_at
        FROM users
        WHERE role = 'student'
    """

    params = []

    if search:
        query += """
            AND (name LIKE ? OR email LIKE ? OR phone LIKE ?)
        """
        search_term = f"%{search}%"
        params.extend([search_term, search_term, search_term])

    if status:
        if status == "active":
            query += " AND is_active = 1"
        elif status == "inactive":
            query += " AND is_active = 0"
        else:
            return jsonify({"error": "Invalid status. Use active or inactive."}), 400

    query += " ORDER BY created_at DESC"

    connection = get_db_connection()

    try:
        students = connection.execute(query, params).fetchall()

        return jsonify({
            "total": len(students),
            "students": [dict(row) for row in students]
        }), 200

    finally:
        connection.close()


# get student details

@admin_bp.route("/students/<int:student_id>", methods=["GET"])
@role_required("admin")
def get_student(student_id):
    connection = get_db_connection()

    try:
        student = connection.execute(
            """
            SELECT id, name, email, phone, is_active, created_at FROM users WHERE id = ? AND role = 'student'
            """,
            (student_id,)
        ).fetchone()

        if not student:
            return jsonify({"error": "Student not found."}), 404

        return jsonify({
            "student": dict(student)
        }), 200

    finally:
        connection.close()


# update student details

@admin_bp.route("/students/<int:student_id>", methods=["PUT"])
@role_required("admin")
def update_student(student_id):
    data = request.get_json() or {}

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    phone = data.get("phone", "").strip()

    if not name or not email:
        return jsonify({
            "error": "Name and email are required."
        }), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "Enter a valid email address."}), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        student = cursor.execute(
            """
            SELECT id FROM users WHERE id = ? AND role = 'student'
            """,
            (student_id,)
        ).fetchone()

        if not student:
            return jsonify({"error": "Student not found."}), 404

        cursor.execute(
            """
            UPDATE users SET name = ?, email = ?, phone = ? WHERE id = ? AND role = 'student'
            """,
            (name, email, phone, student_id)
        )

        connection.commit()

        return jsonify({
            "message": "Student details updated successfully."
        }), 200

    except sqlite3.IntegrityError:
        connection.rollback()
        return jsonify({"error": "Email address is already registered."}), 409

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# update student account status

@admin_bp.route("/students/<int:student_id>/status", methods=["PATCH"])
@role_required("admin")
def update_student_status(student_id):
    data = request.get_json() or {}

    is_active = data.get("is_active")

    if not isinstance(is_active, bool):
        return jsonify({
            "error": "is_active must be true or false."
        }), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        student = cursor.execute(
            """
            SELECT id FROM users WHERE id = ? AND role = 'student'
            """,
            (student_id,)
        ).fetchone()

        if not student:
            return jsonify({"error": "Student not found."}), 404

        cursor.execute(
            """
            UPDATE users SET is_active = ? WHERE id = ? AND role = 'student'
            """,
            (int(is_active), student_id)
        )

        connection.commit()

        return jsonify({
            "message": "Student account status updated successfully.",
            "is_active": is_active
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

# SLOT MANAGEMENTS

# get all examination slots

@admin_bp.route("/slots", methods=["GET"])
@role_required("admin")
def get_all_slots():
    search = request.args.get("search", "").strip()
    examination_id = request.args.get("examination_id", "").strip()
    examiner_id = request.args.get("examiner_id", "").strip()
    status = request.args.get("status", "").strip()
    examination_date = request.args.get("date", "").strip()

    key = cache_key(
        "admin:schedules:list", search=search, examination_id=examination_id,
        examiner_id=examiner_id, status=status, date=examination_date
    )
    cached = cache_get(key)
    if cached is not None:
        return jsonify(cached), 200

    query = """
        SELECT slots.*, examinations.examination_name, courses.course_code, users.name AS examiner_name
        FROM slots
        JOIN examinations ON slots.examination_id = examinations.id
        JOIN courses ON examinations.course_id = courses.id
        JOIN users ON slots.examiner_id = users.id
        WHERE 1 = 1
    """

    params = []

    if search:
        query += """
            AND (
                examinations.examination_name LIKE ?
                OR courses.course_code LIKE ?
                OR users.name LIKE ?
            )
        """
        search_term = f"%{search}%"
        params.extend([search_term, search_term, search_term])

    if examination_id:
        try:
            examination_id = int(examination_id)
        except ValueError:
            return jsonify({"error": "Invalid examination ID."}), 400

        query += " AND slots.examination_id = ?"
        params.append(examination_id)

    if examiner_id:
        try:
            examiner_id = int(examiner_id)
        except ValueError:
            return jsonify({"error": "Invalid examiner ID."}), 400

        query += " AND slots.examiner_id = ?"
        params.append(examiner_id)

    if status:
        if status not in ["available", "full", "cancelled", "completed"]:
            return jsonify({"error": "Invalid slot status."}), 400

        query += " AND slots.status = ?"
        params.append(status)

    if examination_date:
        try:
            datetime.strptime(examination_date, "%Y-%m-%d")
        except ValueError:
            return jsonify({"error": "Date must use YYYY-MM-DD format."}), 400

        query += " AND slots.examination_date = ?"
        params.append(examination_date)

    query += " ORDER BY slots.examination_date, slots.start_time"

    connection = get_db_connection()

    try:
        slots = connection.execute(query, params).fetchall()

        result = {
            "total": len(slots),
            "slots": [dict(row) for row in slots]
        }
        cache_set(key, result)
        return jsonify(result), 200

    finally:
        connection.close()


# get slot details

@admin_bp.route("/slots/<int:slot_id>", methods=["GET"])
@role_required("admin")
def get_slot_details(slot_id):
    connection = get_db_connection()

    try:
        slot = connection.execute(
            """
            SELECT slots.*, examinations.examination_name, courses.course_code, users.name AS examiner_name FROM slots
            JOIN examinations ON slots.examination_id = examinations.id
            JOIN courses ON examinations.course_id = courses.id
            JOIN users ON slots.examiner_id = users.id
            WHERE slots.id = ?
            """,
            (slot_id,)
        ).fetchone()

        if not slot:
            return jsonify({"error": "Slot not found."}), 404

        bookings = connection.execute(
            """
            SELECT bookings.id, bookings.student_id, bookings.status, users.name AS student_name, users.email AS student_email
            FROM bookings
            JOIN users ON bookings.student_id = users.id
            WHERE bookings.slot_id = ? ORDER BY bookings.id DESC
            """,
            (slot_id,)
        ).fetchall()

        return jsonify({
            "slot": dict(slot),
            "total_bookings": len(bookings),
            "bookings": [dict(row) for row in bookings]
        }), 200

    finally:
        connection.close()


# reschedule slot and change assigned examiner

@admin_bp.route("/slots/<int:slot_id>", methods=["PUT"])
@role_required("admin")
def update_slot(slot_id):
    data = request.get_json() or {}

    examination_date = data.get("examination_date", "").strip()
    start_time = data.get("start_time", "").strip()
    end_time = data.get("end_time", "").strip()
    examiner_id = data.get("examiner_id")

    if not examination_date or not start_time or not end_time:
        return jsonify({
            "error": "Examination date, start time and end time are required."
        }), 400

    try:
        datetime.strptime(examination_date, "%Y-%m-%d")
        start = datetime.strptime(start_time, "%H:%M").time()
        end = datetime.strptime(end_time, "%H:%M").time()
    except ValueError:
        return jsonify({
            "error": "Invalid date or time format. Use YYYY-MM-DD and HH:MM."
        }), 400

    if start >= end:
        return jsonify({
            "error": "End time must be after start time."
        }), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        slot = cursor.execute(
            """
            SELECT * FROM slots WHERE id = ?
            """,
            (slot_id,)
        ).fetchone()

        if not slot:
            return jsonify({"error": "Slot not found."}), 404

        if slot["status"] in ["cancelled", "completed"]:
            return jsonify({
                "error": "Cancelled or completed slots cannot be updated."
            }), 409

        if slot["examination_date"] != examination_date:
            active_bookings = cursor.execute(
                """
                SELECT id FROM bookings WHERE slot_id = ? AND status = 'booked' LIMIT 1
                """,
                (slot_id,)
            ).fetchone()

            if active_bookings:
                return jsonify({
                    "error": "This slot has active bookings. Reschedule the bookings first."
                }), 409

        if examiner_id is None:
            examiner_id = slot["examiner_id"]
        else:
            try:
                examiner_id = int(examiner_id)
            except (ValueError, TypeError):
                return jsonify({"error": "Invalid examiner ID."}), 400

            examiner = cursor.execute(
                """
                SELECT id FROM examination_examiners
                WHERE examination_id = ? AND examiner_id = ?
                """,
                (slot["examination_id"], examiner_id)
            ).fetchone()

            if not examiner:
                return jsonify({
                    "error": "Examiner is not assigned to this examination."
                }), 400

        capacity = data.get("maximum_capacity", slot["maximum_capacity"])

        try:
            capacity = int(capacity)
        except (ValueError, TypeError):
            return jsonify({"error": "Invalid slot capacity."}), 400

        booked_count = cursor.execute(
            """
            SELECT COUNT(*) AS total FROM bookings WHERE slot_id = ? AND status = 'booked'
            """,
            (slot_id,)
        ).fetchone()["total"]

        if capacity <= 0 or capacity < booked_count:
            return jsonify({
                "error": "Capacity cannot be less than the number of active bookings."
            }), 400

        available_seats = capacity - booked_count

        if available_seats == 0:
            slot_status = "full"
        else:
            slot_status = "available"

        cursor.execute(
            """
            UPDATE slots
            SET
                examination_date = ?,
                start_time = ?,
                end_time = ?,
                examiner_id = ?,
                maximum_capacity = ?,
                available_seats = ?,
                status = ?
            WHERE id = ?
            """,
            (
                examination_date,
                start_time,
                end_time,
                examiner_id,
                capacity,
                available_seats,
                slot_status,
                slot_id
            )
        )

        connection.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Slot updated successfully.",
            "available_seats": available_seats
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# cancel examination slot

@admin_bp.route("/slots/<int:slot_id>/cancel", methods=["PATCH"])
@role_required("admin")
def cancel_slot(slot_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        slot = cursor.execute(
            """
            SELECT id, status
            FROM slots
            WHERE id = ?
            """,
            (slot_id,)
        ).fetchone()

        if not slot:
            return jsonify({"error": "Slot not found."}), 404

        if slot["status"] == "cancelled":
            return jsonify({"error": "Slot is already cancelled."}), 409

        if slot["status"] == "completed":
            return jsonify({
                "error": "Completed slots cannot be cancelled."
            }), 409

        bookings = cursor.execute(
            """
            SELECT id FROM bookings WHERE slot_id = ? AND status = 'booked' LIMIT 1
            """,
            (slot_id,)
        ).fetchone()

        if bookings:
            return jsonify({
                "error": "Slot has active bookings. Reschedule or cancel bookings before cancelling this slot."
            }), 409

        cursor.execute(
            """
            UPDATE slots SET status = 'cancelled', available_seats = 0 WHERE id = ?
            """,
            (slot_id,)
        )

        connection.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Slot cancelled successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

# BOOKINGS MANAGEMENT


# get all bookings

@admin_bp.route("/bookings", methods=["GET"])
@role_required("admin")
def get_all_bookings():
    search = request.args.get("search", "").strip()
    examination_id = request.args.get("examination_id", "").strip()
    student_id = request.args.get("student_id", "").strip()
    status = request.args.get("status", "").strip()

    query = """
        SELECT bookings.*, users.name AS student_name, users.email AS student_email, examinations.examination_name, courses.course_code, slots.examination_date, slots.start_time, slots.end_time, examiner.name AS examiner_name
        FROM bookings
        JOIN users ON bookings.student_id = users.id
        JOIN examinations ON bookings.examination_id = examinations.id
        JOIN courses ON examinations.course_id = courses.id
        JOIN slots ON bookings.slot_id = slots.id
        JOIN users AS examiner ON slots.examiner_id = examiner.id
        WHERE 1 = 1
    """

    params = []

    if search:
        query += """
            AND (
                users.name LIKE ?
                OR users.email LIKE ?
                OR examinations.examination_name LIKE ?
                OR courses.course_code LIKE ?
                OR examiner.name LIKE ?
            )
        """
        search_term = f"%{search}%"
        params.extend([
            search_term,
            search_term,
            search_term,
            search_term,
            search_term
        ])

    if examination_id:
        try:
            examination_id = int(examination_id)
        except ValueError:
            return jsonify({"error": "Invalid examination ID."}), 400

        query += " AND bookings.examination_id = ?"
        params.append(examination_id)

    if student_id:
        try:
            student_id = int(student_id)
        except ValueError:
            return jsonify({"error": "Invalid student ID."}), 400

        query += " AND bookings.student_id = ?"
        params.append(student_id)

    if status:
        if status not in ["booked", "cancelled", "completed"]:
            return jsonify({"error": "Invalid booking status."}), 400

        query += " AND bookings.status = ?"
        params.append(status)

    query += " ORDER BY bookings.booking_date DESC"

    connection = get_db_connection()

    try:
        bookings = connection.execute(query, params).fetchall()

        return jsonify({
            "total": len(bookings),
            "bookings": [dict(row) for row in bookings]
        }), 200

    finally:
        connection.close()


# get booking details

@admin_bp.route("/bookings/<int:booking_id>", methods=["GET"])
@role_required("admin")
def get_booking_details(booking_id):
    connection = get_db_connection()

    try:
        booking = connection.execute(
            """
            SELECT
                bookings.*,
                users.name AS student_name,
                users.email AS student_email,
                users.phone AS student_phone,
                examinations.examination_name,
                courses.course_code,
                slots.examination_date,
                slots.start_time,
                slots.end_time,
                slots.examiner_id,
                examiner.name AS examiner_name
            FROM bookings
            JOIN users ON bookings.student_id = users.id
            JOIN examinations ON bookings.examination_id = examinations.id
            JOIN courses ON examinations.course_id = courses.id
            JOIN slots ON bookings.slot_id = slots.id
            JOIN users AS examiner ON slots.examiner_id = examiner.id
            WHERE bookings.id = ?
            """,
            (booking_id,)
        ).fetchone()

        if not booking:
            return jsonify({"error": "Booking not found."}), 404

        return jsonify({
            "booking": dict(booking)
        }), 200

    finally:
        connection.close()


# reschedule booking and reassign examiner

@admin_bp.route("/bookings/<int:booking_id>/reschedule", methods=["PUT"])
@role_required("admin")
def reschedule_booking(booking_id):
    data = request.get_json() or {}

    try:
        new_slot_id = int(data.get("slot_id"))
    except (ValueError, TypeError):
        return jsonify({"error": "Valid slot ID is required."}), 400

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        booking = cursor.execute(
            """
            SELECT * FROM bookings WHERE id = ?
            """,
            (booking_id,)
        ).fetchone()

        if not booking:
            return jsonify({"error": "Booking not found."}), 404

        if booking["status"] != "booked":
            return jsonify({
                "error": "Only active bookings can be rescheduled."
            }), 409

        old_slot_id = booking["slot_id"]

        if old_slot_id == new_slot_id:
            return jsonify({
                "error": "Student is already booked in this slot."
            }), 400

        old_slot = cursor.execute(
            """
            SELECT * FROM slots WHERE id = ?
            """,
            (old_slot_id,)
        ).fetchone()

        new_slot = cursor.execute(
            """
            SELECT * FROM slots WHERE id = ?
            """,
            (new_slot_id,)
        ).fetchone()

        if not new_slot:
            return jsonify({"error": "New slot not found."}), 404

        if new_slot["examination_id"] != booking["examination_id"]:
            return jsonify({
                "error": "New slot must belong to the same examination."
            }), 400

        if new_slot["status"] != "available" or new_slot["available_seats"] <= 0:
            return jsonify({
                "error": "The selected slot is not available."
            }), 409

        if new_slot["examiner_id"] == old_slot["examiner_id"]:
            examiner_changed = False
        else:
            examiner_changed = True

        cursor.execute(
            """
            UPDATE bookings SET slot_id = ?, booking_date = CURRENT_TIMESTAMP WHERE id = ?
            """,
            (new_slot_id, booking_id)
        )

        # update old slot capacity
        old_available_seats = old_slot["available_seats"] + 1

        old_status = "available"

        cursor.execute(
            """
            UPDATE slots SET available_seats = ?, status = ? WHERE id = ?
            """,
            (old_available_seats, old_status, old_slot_id)
        )

        # update new slot capacity
        new_available_seats = new_slot["available_seats"] - 1

        if new_available_seats == 0:
            new_status = "full"
        else:
            new_status = "available"

        cursor.execute(
            """
            UPDATE slots SET available_seats = ?, status = ? WHERE id = ?
            """,
            (new_available_seats, new_status, new_slot_id)
        )

        connection.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Booking rescheduled successfully.",
            "old_slot_id": old_slot_id,
            "new_slot_id": new_slot_id,
            "examiner_changed": examiner_changed
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# cancel booking

@admin_bp.route("/bookings/<int:booking_id>/cancel", methods=["PATCH"])
@role_required("admin")
def cancel_booking(booking_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        booking = cursor.execute(
            """
            SELECT * FROM bookings WHERE id = ?
            """,
            (booking_id,)
        ).fetchone()

        if not booking:
            return jsonify({"error": "Booking not found."}), 404

        if booking["status"] != "booked":
            return jsonify({
                "error": "Only active bookings can be cancelled."
            }), 409

        slot = cursor.execute(
            """
            SELECT *
            FROM slots
            WHERE id = ?
            """,
            (booking["slot_id"],)
        ).fetchone()

        cursor.execute(
            """
            UPDATE bookings SET status = 'cancelled' WHERE id = ?
            """,
            (booking_id,)
        )

        if slot and slot["status"] not in ["cancelled", "completed"]:
            available_seats = slot["available_seats"] + 1

            cursor.execute(
                """
                UPDATE slots SET available_seats = ?, status = 'available' WHERE id = ?
                """,
                (available_seats, booking["slot_id"])
            )

        connection.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Booking cancelled successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# EVALUATION MANAGEMENT


# get all evaluations for an examination

@admin_bp.route("/exams/<int:exam_id>/evaluations", methods=["GET"])
@role_required("admin")
def get_examination_evaluations(exam_id):
    status = request.args.get("status", "").strip()

    connection = get_db_connection()

    try:
        exam = connection.execute(
            """
            SELECT id, examination_name, maximum_marks
            FROM examinations
            WHERE id = ?
            """,
            (exam_id,)
        ).fetchone()

        if not exam:
            return jsonify({"error": "Examination not found."}), 404

        query = """
            SELECT evaluations.*, bookings.student_id, students.name AS student_name, students.email AS student_email, examiner.name AS examiner_name, slots.examination_date
            FROM evaluations
            JOIN bookings ON evaluations.booking_id = bookings.id
            JOIN users AS students ON bookings.student_id = students.id
            JOIN users AS examiner ON evaluations.examiner_id = examiner.id
            JOIN slots ON bookings.slot_id = slots.id
            WHERE bookings.examination_id = ?
        """

        params = [exam_id]

        if status:
            if status not in ["pending", "submitted", "published"]:
                return jsonify({"error": "Invalid evaluation status."}), 400

            query += " AND evaluations.status = ?"
            params.append(status)

        query += " ORDER BY evaluations.evaluation_date DESC"

        evaluations = connection.execute(query, params).fetchall()

        return jsonify({
            "exam": dict(exam),
            "total": len(evaluations),
            "evaluations": [dict(row) for row in evaluations]
        }), 200

    finally:
        connection.close()


# get evaluation details

@admin_bp.route("/evaluations/<int:evaluation_id>", methods=["GET"])
@role_required("admin")
def get_evaluation_details(evaluation_id):
    connection = get_db_connection()

    try:
        evaluation = connection.execute(
            """
            SELECT
                evaluations.*,
                bookings.student_id,
                students.name AS student_name,
                students.email AS student_email,
                examiner.name AS examiner_name,
                examinations.examination_name,
                examinations.maximum_marks,
                slots.examination_date
            FROM evaluations
            JOIN bookings ON evaluations.booking_id = bookings.id
            JOIN users AS students ON bookings.student_id = students.id
            JOIN users AS examiner ON evaluations.examiner_id = examiner.id
            JOIN examinations ON bookings.examination_id = examinations.id
            JOIN slots ON bookings.slot_id = slots.id
            WHERE evaluations.id = ?
            """,
            (evaluation_id,)
        ).fetchone()

        if not evaluation:
            return jsonify({"error": "Evaluation not found."}), 404

        scores = connection.execute(
            """
            SELECT evaluation_scores.id, evaluation_scores.rubric_id, rubrics.criterion_name, rubrics.maximum_marks, evaluation_scores.marks_obtained
            FROM evaluation_scores
            JOIN rubrics ON evaluation_scores.rubric_id = rubrics.id
            WHERE evaluation_scores.evaluation_id = ?
            """,
            (evaluation_id,)
        ).fetchall()

        return jsonify({
            "evaluation": dict(evaluation),
            "scores": [dict(row) for row in scores]
        }), 200

    finally:
        connection.close()


# publish individual result

@admin_bp.route("/evaluations/<int:evaluation_id>/publish", methods=["PATCH"])
@role_required("admin")
def publish_result(evaluation_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        evaluation = cursor.execute(
            """
            SELECT id, status
            FROM evaluations
            WHERE id = ?
            """,
            (evaluation_id,)
        ).fetchone()

        if not evaluation:
            return jsonify({"error": "Evaluation not found."}), 404

        if evaluation["status"] == "published":
            return jsonify({"error": "Result is already published."}), 409

        if evaluation["status"] != "submitted":
            return jsonify({
                "error": "Only submitted evaluations can be published."
            }), 409

        cursor.execute(
            """
            UPDATE evaluations
            SET status = 'published'
            WHERE id = ?
            """,
            (evaluation_id,)
        )

        connection.commit()

        return jsonify({
            "message": "Result published successfully."
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# publish all submitted results for an exam

@admin_bp.route("/exams/<int:exam_id>/publish-results",methods=["PATCH"]
)
@role_required("admin")
def publish_exam_results(exam_id):
    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        examination = cursor.execute(
            """
            SELECT id FROM examinations WHERE id = ?
            """,
            (exam_id,)
        ).fetchone()

        if not examination:
            return jsonify({"error": "Examination not found."}), 404

        cursor.execute(
            """
            UPDATE evaluations
            SET status = 'published'
            WHERE status = 'submitted'
            AND booking_id IN (
                SELECT id
                FROM bookings
                WHERE examination_id = ?
            )
            """,
            (exam_id,)
        )

        published_count = cursor.rowcount

        connection.commit()

        return jsonify({
            "message": "Examination results published successfully.",
            "published_count": published_count
        }), 200

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# get published results

@admin_bp.route("/exams/<int:exam_id>/results",methods=["GET"]
)
@role_required("admin")
def get_published_results(exam_id):
    connection = get_db_connection()

    try:
        examination = connection.execute(
            """
            SELECT id, examination_name, maximum_marks FROM examinations WHERE id = ?
            """,
            (exam_id,)
        ).fetchone()

        if not examination:
            return jsonify({"error": "Examination not found."}), 404

        results = connection.execute(
            """
            SELECT evaluations.id AS evaluation_id, evaluations.total_marks, evaluations.remarks, evaluations.evaluation_date, bookings.id AS booking_id, bookings.student_id, students.name AS student_name, students.email AS student_email, examiner.name AS examiner_name, slots.examination_date
            FROM evaluations
            JOIN bookings ON evaluations.booking_id = bookings.id
            JOIN users AS students ON bookings.student_id = students.id
            JOIN users AS examiner ON evaluations.examiner_id = examiner.id
            JOIN slots ON bookings.slot_id = slots.id
            WHERE bookings.examination_id = ?
            AND evaluations.status = 'published'
            ORDER BY students.name
            """,
            (exam_id,)
        ).fetchall()

        return jsonify({
            "exam": dict(examination),
            "total_results": len(results),
            "results": [dict(row) for row in results]
        }), 200

    finally:
        connection.close()


# ADMIN

# admin dashboard
@admin_bp.route("/dashboard", methods=["GET"])
@role_required("admin")
def admin_dashboard():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # total courses
        cursor.execute("SELECT COUNT(*) FROM courses")
        total_courses = cursor.fetchone()[0]

        # total examinations
        cursor.execute("SELECT COUNT(*) FROM examinations")
        total_examinations = cursor.fetchone()[0]

        # total students
        cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'student'")
        total_students = cursor.fetchone()[0]

        # total examiners
        cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'examiner'")
        total_examiners = cursor.fetchone()[0]

        # total exam slots
        cursor.execute("SELECT COUNT(*) FROM slots")
        total_slots = cursor.fetchone()[0]

        # total bookings
        cursor.execute("SELECT COUNT(*) FROM bookings")
        total_bookings = cursor.fetchone()[0]

        return jsonify({
            "total_courses": total_courses,
            "total_examinations": total_examinations,
            "total_students": total_students,
            "total_examiners": total_examiners,
            "total_slots": total_slots,
            "total_bookings": total_bookings
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()
