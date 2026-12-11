import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, send_file
from flask_jwt_extended import get_jwt_identity
from database.db import get_db_connection
from utils.decorators import role_required
from utils.cache import cache_clear, cache_get, cache_key, cache_set
from utils.examination_lifecycle import get_examination_message, get_examination_stage, today_iso
from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash
from history_export import EXPORT_RETENTION_DAYS, export_file_path, generate_student_history_export

student_bp = Blueprint("student", __name__, url_prefix="/api/student")


# student dashboard
@student_bp.route("/dashboard", methods=["GET"])
@role_required("student")
def student_dashboard():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())
        today = today_iso()

        # available exams
        cursor.execute("""
            SELECT e.id, e.examination_name, e.examination_type,
                   e.duration, e.maximum_marks, c.course_code, c.course_name
            FROM examinations e
            JOIN courses c ON e.course_id = c.id
            WHERE e.status NOT IN ('draft', 'closed', 'completed')
            AND ? BETWEEN e.slot_booking_start AND e.slot_booking_end
            AND c.status = 'active'
        """, (today,))

        available_exams = [dict(row) for row in cursor.fetchall()]

        # available slots
        cursor.execute("""
            SELECT s.id, s.examination_id, e.examination_name, s.examination_date, s.start_time, s.end_time, s.available_seats, u.name AS examiner_name
            FROM slots s
            JOIN examinations e ON s.examination_id = e.id
            JOIN users u ON s.examiner_id = u.id
            WHERE s.status = 'available'
            AND s.available_seats > 0
            AND e.status NOT IN ('draft', 'closed', 'completed')
            AND ? BETWEEN e.slot_booking_start AND e.slot_booking_end
            AND NOT EXISTS (
                SELECT 1
                FROM bookings b
                WHERE b.student_id = ?
                AND b.examination_id = e.id
                AND b.status = 'booked'
            )
            ORDER BY s.examination_date, s.start_time
        """, (today, student_id))

        available_slots = [dict(row) for row in cursor.fetchall()]

        # upcoming exams
        cursor.execute("""
            SELECT b.id AS booking_id, e.examination_name,
                   c.course_code, s.examination_date, s.start_time,
                   s.end_time, u.name AS examiner_name,
                   b.status AS booking_status
            FROM bookings b
            JOIN slots s ON b.slot_id = s.id
            JOIN examinations e ON b.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            JOIN users u ON s.examiner_id = u.id
            WHERE b.student_id = ?
            AND b.status = 'booked'
            AND s.examination_date >= ?
            ORDER BY s.examination_date, s.start_time
        """, (student_id, today))

        upcoming_exams = [dict(row) for row in cursor.fetchall()]

        # booked examination slots
        cursor.execute("""
            SELECT b.id AS booking_id, e.examination_name,
                   s.examination_date, s.start_time, s.end_time,
                   u.name AS examiner_name, b.status AS booking_status
            FROM bookings b
            JOIN slots s ON b.slot_id = s.id
            JOIN examinations e ON b.examination_id = e.id
            JOIN users u ON s.examiner_id = u.id
            WHERE b.student_id = ?
            AND b.status = 'booked'
            ORDER BY s.examination_date DESC, s.start_time DESC
        """, (student_id,))

        booked_slots = [dict(row) for row in cursor.fetchall()]

        # published results
        cursor.execute("""
            SELECT e.id AS evaluation_id, ex.examination_name, ev.total_marks, ev.remarks, ev.evaluation_date, ev.status
            FROM evaluations ev
            JOIN bookings b ON ev.booking_id = b.id
            JOIN examinations ex ON b.examination_id = ex.id
            JOIN evaluations e ON e.id = ev.id
            WHERE b.student_id = ?
            AND ev.status = 'published'
            ORDER BY ev.evaluation_date DESC
        """, (student_id,))

        published_results = [dict(row) for row in cursor.fetchall()]

        return jsonify({
            "available_exams": available_exams,
            "available_slots": available_slots,
            "upcoming_exams": upcoming_exams,
            "booked_slots": booked_slots,
            "published_results": published_results
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()

# get student profile
@student_bp.route("/profile", methods=["GET"])
@role_required("student")
def get_student_profile():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())

        cursor.execute("""
            SELECT id, name, email, phone, created_at FROM users WHERE id = ? AND role = 'student'
        """, (student_id,))

        student = cursor.fetchone()

        if not student:
            return jsonify({"error": "Student not found"}), 404

        return jsonify(dict(student)), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()

# update student profile
@student_bp.route("/profile", methods=["PUT"])
@role_required("student")
def update_student_profile():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())
        data = request.get_json()

        name = data.get("name")
        email = data.get("email")
        phone = data.get("phone")
        password = data.get("password")

        if not name or not email:
            return jsonify({"error": "Name and email are required"}), 400

        cursor.execute("""
            SELECT id FROM users WHERE email = ? AND id != ?
        """, (email, student_id))

        if cursor.fetchone():
            return jsonify({"error": "Email already exists"}), 409

        if password:
            password_hash = generate_password_hash(password)

            cursor.execute("""
                UPDATE users SET name = ?, email = ?, phone = ?, password_hash = ? WHERE id = ? AND role = 'student'
            """, (name, email, phone, password_hash, student_id))

        else:
            cursor.execute("""
                UPDATE users SET name = ?, email = ?, phone = ? WHERE id = ? AND role = 'student'
            """, (name, email, phone, student_id))

        conn.commit()

        return jsonify({"message": "Profile updated successfully"}), 200

    except Exception as e:
        if "conn" in locals():
            conn.rollback()

        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()

# search exams
@student_bp.route("/exams", methods=["GET"])
@role_required("student")
def search_exams():
    try:
        search = request.args.get("search", "").strip()
        exam_type = request.args.get("type")
        course_id = request.args.get("course_id")
        status = request.args.get("status")
        today = today_iso()
        key = cache_key(
            "student:examinations:list", search=search, exam_type=exam_type,
            course_id=course_id, status=status, today=today
        )
        cached = cache_get(key)
        if cached is not None:
            return jsonify(cached), 200

        conn = get_db_connection()
        cursor = conn.cursor()

        query = """
            SELECT e.id, e.examination_name, e.examination_type, e.duration, e.maximum_marks,
                   e.status, e.slot_creation_start, e.slot_creation_end,
                   e.slot_booking_start, e.slot_booking_end, c.course_code, c.course_name
            FROM examinations e
            JOIN courses c ON e.course_id = c.id
            WHERE c.status = 'active'
        """

        params = []

        if search:
            query += """
                AND (e.examination_name LIKE ?
                OR c.course_name LIKE ?
                OR c.course_code LIKE ?)
            """
            params.extend([
                f"%{search}%",
                f"%{search}%",
                f"%{search}%"
            ])

        if exam_type:
            query += " AND e.examination_type = ?"
            params.append(exam_type)

        if course_id:
            query += " AND e.course_id = ?"
            params.append(course_id)

        if status:
            query += " AND e.status = ?"
            params.append(status)

        query += " ORDER BY e.created_at DESC"

        cursor.execute(query, params)

        exams = [dict(row) for row in cursor.fetchall()]
        for exam in exams:
            exam["lifecycle_stage"] = get_examination_stage(exam, today)
            exam["lifecycle_message"] = get_examination_message(exam, exam["lifecycle_stage"])

        result = {
            "total": len(exams),
            "examinations": exams
        }
        cache_set(key, result)
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()

# get available exam slots
@student_bp.route("/exams/<int:exam_id>/slots", methods=["GET"])
@role_required("student")
def get_available_slots(exam_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())

        # check examination
        cursor.execute("""
            SELECT id, status, slot_creation_start, slot_creation_end,
                   slot_booking_start, slot_booking_end
            FROM examinations WHERE id = ?
        """, (exam_id,))

        exam = cursor.fetchone()

        if not exam:
            return jsonify({"error": "Exam not found"}), 404

        stage = get_examination_stage(exam)
        message = get_examination_message(exam, stage)
        if stage != "booking_open":
            return jsonify({"error": message, "lifecycle_stage": stage}), 400

        # check existing booking
        cursor.execute("""
            SELECT id FROM bookings WHERE student_id = ? AND examination_id = ? AND status = 'booked'
        """, (student_id, exam_id))

        if cursor.fetchone():
            return jsonify({"error": "You have already booked this examination"}), 409

        key = cache_key(
            "student:schedules:available", exam_id=exam_id,
            student_id=student_id, date=today_iso()
        )
        cached = cache_get(key)
        if cached is not None:
            return jsonify(cached), 200

        # get available slots
        cursor.execute("""
            SELECT s.id, s.examination_date, s.start_time, s.end_time, s.available_seats, u.name AS examiner_name
            FROM slots s
            JOIN users u ON s.examiner_id = u.id
            WHERE s.examination_id = ? AND s.status = 'available'
              AND s.available_seats > 0 AND s.examination_date >= ?
            ORDER BY s.examination_date, s.start_time
        """, (exam_id, today_iso()))

        slots = [dict(row) for row in cursor.fetchall()]
        cursor.execute(
            "SELECT COUNT(*) FROM slots WHERE examination_id = ? AND status != 'cancelled'",
            (exam_id,)
        )
        total_created = cursor.fetchone()[0]

        result = {
            "total": len(slots),
            "slots": slots,
            "total_created": total_created,
            "lifecycle_stage": stage,
            "message": message
        }
        cache_set(key, result)
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# book exam slot
@student_bp.route("/bookings", methods=["POST"])
@role_required("student")
def book_exam_slot():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())
        data = request.get_json()

        slot_id = data.get("slot_id")

        if not slot_id:
            return jsonify({"error": "Slot ID is required"}), 400

        # start transaction
        cursor.execute("BEGIN IMMEDIATE")

        # get slot and exam details
        cursor.execute("""
            SELECT s.id, s.examination_id, s.available_seats, s.status,
                   s.examination_date, e.status AS examination_status,
                   e.slot_creation_start, e.slot_creation_end,
                   e.slot_booking_start, e.slot_booking_end
            FROM slots s
            JOIN examinations e ON s.examination_id = e.id
            WHERE s.id = ?
        """, (slot_id,))

        slot = cursor.fetchone()

        if not slot:
            conn.rollback()
            return jsonify({"error": "Slot not found"}), 404

        stage = get_examination_stage({
            "status": slot["examination_status"],
            "slot_creation_start": slot["slot_creation_start"],
            "slot_creation_end": slot["slot_creation_end"],
            "slot_booking_start": slot["slot_booking_start"],
            "slot_booking_end": slot["slot_booking_end"],
        })
        if stage != "booking_open":
            conn.rollback()
            return jsonify({"error": get_examination_message(slot, stage), "lifecycle_stage": stage}), 400

        # check slot availability
        if slot["status"] != "available" or slot["available_seats"] <= 0:
            conn.rollback()
            return jsonify({"error": "No seats available"}), 400

        if slot["examination_date"] < today_iso():
            conn.rollback()
            return jsonify({"error": "Cannot book a past exam slot"}), 400

        # check existing booking
        cursor.execute("""
            SELECT id, status FROM bookings WHERE student_id = ? AND examination_id = ?
        """, (student_id, slot["examination_id"]))

        existing_booking = cursor.fetchone()

        if existing_booking and existing_booking["status"] == "booked":
            conn.rollback()
            return jsonify({"error": "You have already booked this exam"}), 409

        # update existing cancelled booking or create new booking
        if existing_booking:
            cursor.execute("""
                UPDATE bookings SET slot_id = ?, booking_date = CURRENT_TIMESTAMP, status = 'booked'
                WHERE id = ?
            """, (slot_id, existing_booking["id"]))

            booking_id = existing_booking["id"]

        else:
            cursor.execute("""
                INSERT INTO bookings (student_id, examination_id, slot_id, status) VALUES (?, ?, ?, 'booked')
            """, (student_id, slot["examination_id"], slot_id))

            booking_id = cursor.lastrowid

        # decrease available seats
        available_seats = slot["available_seats"] - 1

        if available_seats == 0:
            slot_status = "full"
        else:
            slot_status = "available"

        cursor.execute("""
            UPDATE slots SET available_seats = ?, status = ? WHERE id = ?
        """, (available_seats, slot_status, slot_id))

        conn.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "exam slot booked successfully",
            "booking_id": booking_id,
            "slot_id": slot_id
        }), 201

    except Exception as e:
        if "conn" in locals():
            conn.rollback()

        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()

# get exam history
@student_bp.route("/history", methods=["GET"])
@role_required("student")
def get_exam_history():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())

        cursor.execute("""
            SELECT b.id AS booking_id,
                   b.booking_date,
                   b.status AS booking_status,
                   e.id AS examination_id,
                   e.examination_name,
                   e.examination_type,
                   e.status AS examination_status,
                   c.course_code,
                   c.course_name,
                   s.examination_date,
                   s.start_time,
                   s.end_time,
                   u.name AS examiner_name,
                   ev.total_marks,
                   ev.remarks,
                   ev.status AS evaluation_status
            FROM bookings b
            JOIN examinations e ON b.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            JOIN slots s ON b.slot_id = s.id
            JOIN users u ON s.examiner_id = u.id
            LEFT JOIN evaluations ev
                ON b.id = ev.booking_id
                AND ev.status = 'published'
            WHERE b.student_id = ?
            ORDER BY s.examination_date DESC
        """, (student_id,))

        history = [dict(row) for row in cursor.fetchall()]

        return jsonify({
            "total": len(history),
            "history": history
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


@student_bp.route("/history/export", methods=["POST"])
@role_required("student")
def request_history_export():
    student_id = int(get_jwt_identity())
    job_id = uuid.uuid4().hex
    expires_at = (datetime.now(timezone.utc) + timedelta(days=EXPORT_RETENTION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    connection = get_db_connection()
    try:
        connection.execute(
            """INSERT INTO student_history_exports(job_id, student_id, status, expires_at)
               VALUES (?, ?, 'pending', ?)""",
            (job_id, student_id, expires_at)
        )
        connection.commit()
    finally:
        connection.close()

    try:
        generate_student_history_export.apply_async(args=[job_id])
    except Exception as error:
        connection = get_db_connection()
        try:
            connection.execute(
                """UPDATE student_history_exports SET status = 'failed',
                   error_detail = ?, updated_at = CURRENT_TIMESTAMP WHERE job_id = ?""",
                (type(error).__name__, job_id)
            )
            connection.commit()
        finally:
            connection.close()
        return jsonify({"job_id": job_id, "status": "failed"}), 503

    return jsonify({"job_id": job_id, "status": "pending"}), 202


@student_bp.route("/history/export/<job_id>", methods=["GET"])
@role_required("student")
def get_history_export_status(job_id):
    student_id = int(get_jwt_identity())
    connection = get_db_connection()
    try:
        job = connection.execute(
            """SELECT job_id, status, created_at, completed_at, expires_at, file_name
               FROM student_history_exports WHERE job_id = ? AND student_id = ?""",
            (job_id, student_id)
        ).fetchone()
    finally:
        connection.close()
    if not job:
        return jsonify({"error": "Export not found"}), 404

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    available = job["status"] == "completed" and job["expires_at"] > now
    if available:
        try:
            available = export_file_path(job_id, job["file_name"]).is_file()
        except (TypeError, ValueError):
            available = False
    return jsonify({
        "job_id": job["job_id"],
        "status": job["status"],
        "created_at": job["created_at"],
        "completed_at": job["completed_at"],
        "download_available": available,
    }), 200


@student_bp.route("/history/export/<job_id>/download", methods=["GET"])
@role_required("student")
def download_history_export(job_id):
    student_id = int(get_jwt_identity())
    connection = get_db_connection()
    try:
        job = connection.execute(
            """SELECT status, file_name, expires_at FROM student_history_exports
               WHERE job_id = ? AND student_id = ?""",
            (job_id, student_id)
        ).fetchone()
    finally:
        connection.close()
    if not job:
        return jsonify({"error": "Export not found"}), 404
    if job["status"] != "completed" or job["expires_at"] <= datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"):
        return jsonify({"error": "Export is not available"}), 404

    try:
        path = export_file_path(job_id, job["file_name"])
    except (TypeError, ValueError):
        return jsonify({"error": "Export file is unavailable"}), 404
    if not path.is_file():
        connection = get_db_connection()
        try:
            connection.execute(
                """UPDATE student_history_exports SET status = 'failed', file_name = NULL,
                   error_detail = 'file missing', updated_at = CURRENT_TIMESTAMP
                   WHERE job_id = ? AND student_id = ? AND status = 'completed'""",
                (job_id, student_id)
            )
            connection.commit()
        finally:
            connection.close()
        return jsonify({"error": "Export file is unavailable"}), 404
    return send_file(path, mimetype="text/csv", as_attachment=True, download_name="examination_history.csv")

# get published result details
@student_bp.route("/results/<int:evaluation_id>", methods=["GET"])
@role_required("student")
def get_student_result(evaluation_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        student_id = int(get_jwt_identity())

        # get published evaluation
        cursor.execute("""
            SELECT ev.id, ev.total_marks, ev.remarks, ev.evaluation_date, ev.status, e.examination_name, e.maximum_marks, c.course_name, u.name AS examiner_name
            FROM evaluations ev
            JOIN bookings b ON ev.booking_id = b.id
            JOIN examinations e ON b.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            JOIN users u ON ev.examiner_id = u.id
            WHERE ev.id = ?
            AND b.student_id = ?
            AND ev.status = 'published'
        """, (evaluation_id, student_id))

        result = cursor.fetchone()

        if not result:
            return jsonify({"error": "Published result not found"}), 404

        # get criterion-wise marks
        cursor.execute("""
            SELECT r.criterion_name, r.maximum_marks, r.weightage, es.marks_obtained
            FROM evaluation_scores es
            JOIN rubrics r ON es.rubric_id = r.id
            WHERE es.evaluation_id = ?
        """, (evaluation_id,))

        scores = [dict(row) for row in cursor.fetchall()]

        return jsonify({
            "result": dict(result),
            "scores": scores
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()
