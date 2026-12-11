from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity
from datetime import date, time
from database.db import get_db_connection
from utils.decorators import role_required
from utils.cache import cache_clear, cache_get, cache_key, cache_set
from utils.examination_lifecycle import is_within_date_window, today_iso
import sqlite3

examiner_bp = Blueprint("examiner", __name__, url_prefix="/api/examiner")


# examiner dashboard
@examiner_bp.route("/dashboard", methods=["GET"])
@role_required("examiner")
def examiner_dashboard():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        examiner_id = int(get_jwt_identity())

        # assigned exams
        cursor.execute("""
            SELECT e.id, e.examination_name, e.examination_type,
                   e.status, c.course_code, c.course_name
            FROM examination_examiners ee
            JOIN examinations e ON ee.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            WHERE ee.examiner_id = ?
        """, (examiner_id,))

        exams = [dict(row) for row in cursor.fetchall()]

        # total assigned exams
        cursor.execute("""
            SELECT COUNT(*)
            FROM examination_examiners
            WHERE examiner_id = ?
        """, (examiner_id,))

        total_exams = cursor.fetchone()[0]

        # total slots
        cursor.execute("""
            SELECT COUNT(*)
            FROM slots
            WHERE examiner_id = ?
        """, (examiner_id,))

        total_slots = cursor.fetchone()[0]

        # total booked students
        cursor.execute("""
            SELECT COUNT(*)
            FROM bookings b
            JOIN slots s ON b.slot_id = s.id
            WHERE s.examiner_id = ?
            AND b.status = 'booked'
        """, (examiner_id,))

        total_booked_students = cursor.fetchone()[0]

        # pending evaluations
        cursor.execute("""
            SELECT COUNT(*)
            FROM evaluations
            WHERE examiner_id = ?
            AND status = 'pending'
        """, (examiner_id,))

        pending_evaluations = cursor.fetchone()[0]

        return jsonify({
            "total_exams": total_exams,
            "total_slots": total_slots,
            "total_booked_students": total_booked_students,
            "pending_evaluations": pending_evaluations,
            "assigned_exams": exams
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# get assigned exams
@examiner_bp.route("/exams", methods=["GET"])
@role_required("examiner")
def get_assigned_exams():
    try:
        examiner_id = int(get_jwt_identity())
        key = cache_key("examiner:examinations:list", examiner_id=examiner_id)
        cached = cache_get(key)
        if cached is not None:
            return jsonify(cached), 200

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT e.*, c.course_code, c.course_name
            FROM examination_examiners ee
            JOIN examinations e ON ee.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            WHERE ee.examiner_id = ?
            ORDER BY e.created_at DESC
        """, (examiner_id,))

        exams = [dict(row) for row in cursor.fetchall()]

        result = {
            "total": len(exams),
            "exams": exams
        }
        cache_set(key, result)
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# get exam details and rubrics
@examiner_bp.route("/exams/<int:exam_id>", methods=["GET"])
@role_required("examiner")
def get_examiner_exam(exam_id):
    try:
        examiner_id = int(get_jwt_identity())
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT id FROM examination_examiners WHERE examiner_id = ? AND examination_id = ?",
            (examiner_id, exam_id)
        )
        if not cursor.fetchone():
            return jsonify({"error": "Exam not found or not assigned"}), 404

        key = cache_key("examiner:examinations:detail", examiner_id=examiner_id, exam_id=exam_id)
        cached = cache_get(key)
        if cached is not None:
            return jsonify(cached), 200

        # check examiner assignment
        cursor.execute("""
            SELECT e.*, c.course_code, c.course_name
            FROM examination_examiners ee
            JOIN examinations e ON ee.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            WHERE ee.examiner_id = ? AND e.id = ?
        """, (examiner_id, exam_id))

        exam = cursor.fetchone()

        if not exam:
            return jsonify({"error": "Exam not found or not assigned"}), 404

        # get exam rubrics
        cursor.execute("""
            SELECT id, criterion_name, maximum_marks,
                   weightage, description
            FROM rubrics
            WHERE examination_id = ?
        """, (exam_id,))

        rubrics = [dict(row) for row in cursor.fetchall()]

        result = {
            "exam": dict(exam),
            "rubrics": rubrics
        }
        cache_set(key, result)
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# create exam slot
@examiner_bp.route("/slots", methods=["POST"])
@role_required("examiner")
def create_examiner_slot():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        examiner_id = int(get_jwt_identity())
        data = request.get_json()

        exam_id = data.get("exam_id")
        exam_date = data.get("exam_date")
        start_time = data.get("start_time")
        end_time = data.get("end_time")
        maximum_capacity = data.get("maximum_capacity")
        meeting_link = data.get("meeting_link")

        if not all([exam_id, exam_date, start_time,
                    end_time, maximum_capacity]):
            return jsonify({"error": "All required fields must be provided"}), 400

        # validate date and time
        try:
            exam_date = date.fromisoformat(exam_date)
            start_time = time.fromisoformat(start_time)
            end_time = time.fromisoformat(end_time)
            maximum_capacity = int(maximum_capacity)
        except (ValueError, TypeError):
            return jsonify({"error": "Invalid date, time or capacity format"}), 400

        if exam_date.isoformat() < today_iso():
            return jsonify({"error": "Exam date cannot be in the past"}), 400

        if start_time >= end_time:
            return jsonify({"error": "End time must be after start time"}), 400

        if maximum_capacity <= 0:
            return jsonify({"error": "Capacity must be greater than zero"}), 400

        # check examiner assignment and exam period
        cursor.execute("""
            SELECT e.id, e.status, e.slot_creation_start,
                   e.slot_creation_end
            FROM examination_examiners ee
            JOIN examinations e ON ee.examination_id = e.id
            WHERE ee.examiner_id = ? AND e.id = ?
        """, (examiner_id, exam_id))

        exam = cursor.fetchone()

        if not exam:
            return jsonify({"error": "Exam not assigned to you"}), 403

        if exam["status"] != "slot_creation":
            return jsonify({"error": "Slot creation is not open"}), 400

        # check slot creation period
        if not is_within_date_window(exam["slot_creation_start"], exam["slot_creation_end"]):
            return jsonify({"error": "Slot creation period has ended or not started"}), 400

        # check overlapping slots
        cursor.execute("""
            SELECT id FROM slots
            WHERE examiner_id = ? AND examination_date = ? AND status != 'cancelled' AND start_time < ? AND end_time > ?
        """, (examiner_id, exam_date.isoformat(),
              end_time.isoformat(), start_time.isoformat()))

        if cursor.fetchone():
            return jsonify({"error": "You already have an overlapping slot"}), 409

        # create slot
        cursor.execute("""
            INSERT INTO slots ( examination_id, examiner_id, examination_date, start_time, end_time, maximum_capacity, available_seats, status, meeting_link
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'available', ?)
        """, (
            exam_id,
            examiner_id,
            exam_date.isoformat(),
            start_time.isoformat(),
            end_time.isoformat(),
            maximum_capacity,
            maximum_capacity,
            meeting_link
        ))

        conn.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({
            "message": "Exam slot created successfully",
            "slot_id": cursor.lastrowid
        }), 201

    except Exception as e:
        if "conn" in locals():
            conn.rollback()

        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# get examiner slots
@examiner_bp.route("/slots", methods=["GET"])
@role_required("examiner")
def get_examiner_slots():
    try:
        examiner_id = int(get_jwt_identity())
        key = cache_key("examiner:schedules:list", examiner_id=examiner_id)
        cached = cache_get(key)
        if cached is not None:
            return jsonify(cached), 200

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT s.*, e.examination_name
            FROM slots s
            JOIN examinations e ON s.examination_id = e.id
            WHERE s.examiner_id = ?
            ORDER BY s.examination_date, s.start_time
        """, (examiner_id,))

        slots = [dict(row) for row in cursor.fetchall()]

        result = {
            "total": len(slots),
            "slots": slots
        }
        cache_set(key, result)
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# update examiner slot
@examiner_bp.route("/slots/<int:slot_id>", methods=["PUT"])
@role_required("examiner")
def update_examiner_slot(slot_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        examiner_id = int(get_jwt_identity())
        data = request.get_json()

        exam_date = data.get("exam_date")
        start_time = data.get("start_time")
        end_time = data.get("end_time")
        maximum_capacity = data.get("maximum_capacity")
        meeting_link = data.get("meeting_link")

        if not all([exam_date, start_time, end_time, maximum_capacity]):
            return jsonify({"error": "All required fields must be provided"}), 400

        try:
            exam_date = date.fromisoformat(exam_date)
            start_time = time.fromisoformat(start_time)
            end_time = time.fromisoformat(end_time)
            maximum_capacity = int(maximum_capacity)
        except (ValueError, TypeError):
            return jsonify({"error": "Invalid date, time or capacity format"}), 400

        if exam_date.isoformat() < today_iso():
            return jsonify({"error": "Exam date cannot be in the past"}), 400

        if start_time >= end_time:
            return jsonify({"error": "End time must be after start time"}), 400

        if maximum_capacity <= 0:
            return jsonify({"error": "Capacity must be greater than zero"}), 400

        # get slot
        cursor.execute("""
            SELECT s.*, e.status AS examination_status, e.slot_creation_start, e.slot_creation_end
            FROM slots s
            JOIN examinations e ON s.examination_id = e.id
            WHERE s.id = ? AND s.examiner_id = ?
        """, (slot_id, examiner_id))

        slot = cursor.fetchone()

        if not slot:
            return jsonify({"error": "Slot not found"}), 404

        if slot["status"] in ["cancelled", "completed"]:
            return jsonify({"error": "This slot cannot be updated"}), 400

        if slot["examination_status"] != "slot_creation":
            return jsonify({"error": "Slot modification period is closed"}), 400

        if not is_within_date_window(slot["slot_creation_start"], slot["slot_creation_end"]):
            return jsonify({"error": "Slot modification period has ended"}), 400

        # check existing bookings
        cursor.execute("""
            SELECT COUNT(*) FROM bookings
            WHERE slot_id = ? AND status = 'booked'
        """, (slot_id,))

        booked_students = cursor.fetchone()[0]

        if booked_students > 0:
            return jsonify({"error": "Cannot update a slot after it has been booked"}), 400

        # check overlapping slots
        cursor.execute("""
            SELECT id FROM slots
            WHERE examiner_id = ? AND examination_date = ? AND id != ? AND status != 'cancelled' AND start_time < ? AND end_time > ?
        """, (examiner_id, exam_date.isoformat(), slot_id,
              end_time.isoformat(), start_time.isoformat()))

        if cursor.fetchone():
            return jsonify({"error": "You already have an overlapping slot"}), 409

        # update slot
        cursor.execute("""
            UPDATE slots
            SET examination_date = ?, start_time = ?, end_time = ?, maximum_capacity = ?, available_seats = ?, meeting_link = ?, status = 'available'
            WHERE id = ?
        """, (
            exam_date.isoformat(),
            start_time.isoformat(),
            end_time.isoformat(),
            maximum_capacity,
            maximum_capacity,
            meeting_link,
            slot_id
        ))

        conn.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({"message": "Slot updated successfully"}), 200

    except Exception as e:
        if "conn" in locals():
            conn.rollback()

        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# cancel examiner slot
@examiner_bp.route("/slots/<int:slot_id>", methods=["DELETE"])
@role_required("examiner")
def cancel_examiner_slot(slot_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        examiner_id = int(get_jwt_identity())

        # get slot
        cursor.execute("""
            SELECT s.id, s.status, e.status AS examination_status, e.slot_creation_start, e.slot_creation_end
            FROM slots s
            JOIN examinations e ON s.examination_id = e.id
            WHERE s.id = ? AND s.examiner_id = ?
        """, (slot_id, examiner_id))

        slot = cursor.fetchone()

        if not slot:
            return jsonify({"error": "Slot not found"}), 404

        if slot["status"] in ["cancelled", "completed"]:
            return jsonify({"error": "Slot cannot be cancelled"}), 400

        if slot["examination_status"] != "slot_creation":
            return jsonify({"error": "Slot cancellation period is closed"}), 400

        if not is_within_date_window(slot["slot_creation_start"], slot["slot_creation_end"]):
            return jsonify({"error": "Slot cancellation period has ended"}), 400

        # check bookings
        cursor.execute("""
            SELECT COUNT(*) FROM bookings WHERE slot_id = ? AND status = 'booked'
        """, (slot_id,))

        if cursor.fetchone()[0] > 0:
            return jsonify({"error": "Cannot cancel a slot with active bookings"}), 400

        # cancel slot
        cursor.execute("""
            UPDATE slots SET status = 'cancelled', available_seats = 0 WHERE id = ?
        """, (slot_id,))

        conn.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({"message": "Slot cancelled successfully"}), 200

    except Exception as e:
        if "conn" in locals():
            conn.rollback()

        return jsonify({"error": str(e)}), 500

    finally:
        if "conn" in locals():
            conn.close()


# view students booked in examiner's slot
@examiner_bp.route("/slots/<int:slot_id>/bookings", methods=["GET"])
@role_required("examiner")
def get_slot_bookings(slot_id):
    examiner_id = int(get_jwt_identity())

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT id, examination_id, examination_date, start_time, end_time
            FROM slots
            WHERE id = ? AND examiner_id = ?
            """,
            (slot_id, examiner_id)
        )
        slot = cursor.fetchone()

        if not slot:
            return jsonify({"error": "Slot not found"}), 404

        cursor.execute(
            """
            SELECT b.id AS booking_id, b.status AS booking_status, b.booking_date, u.id AS student_id, u.name AS student_name, u.email AS student_email, u.phone AS student_phone
            FROM bookings b
            JOIN users u ON b.student_id = u.id
            WHERE b.slot_id = ? AND b.status IN ('booked', 'completed')
            ORDER BY u.name
            """,
            (slot_id,)
        )
        bookings = cursor.fetchall()

        return jsonify({
            "slot": dict(slot),
            "bookings": [dict(booking) for booking in bookings]
        }), 200

    finally:
        conn.close()


# view booking details
@examiner_bp.route("/bookings/<int:booking_id>", methods=["GET"])
@role_required("examiner")
def get_examiner_booking(booking_id):
    examiner_id = int(get_jwt_identity())

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT
                b.id AS booking_id,
                b.status AS booking_status,
                b.booking_date,
                u.id AS student_id,
                u.name AS student_name,
                u.email AS student_email,
                u.phone AS student_phone,
                e.id AS examination_id,
                e.examination_name,
                e.examination_type,
                c.course_code,
                c.course_name,
                s.examination_date,
                s.start_time,
                s.end_time
            FROM bookings b
            JOIN users u ON b.student_id = u.id
            JOIN examinations e ON b.examination_id = e.id
            JOIN courses c ON e.course_id = c.id
            JOIN slots s ON b.slot_id = s.id
            WHERE b.id = ? AND s.examiner_id = ?
            """,
            (booking_id, examiner_id)
        )
        booking = cursor.fetchone()

        if not booking:
            return jsonify({"error": "Booking not found"}), 404

        return jsonify({"booking": dict(booking)}), 200

    finally:
        conn.close()


# create evaluation
@examiner_bp.route("/evaluations", methods=["POST"])
@role_required("examiner")
def create_evaluation():
    examiner_id = int(get_jwt_identity())
    data = request.get_json()

    booking_id = data.get("booking_id")
    remarks = data.get("remarks", "")
    scores = data.get("scores")

    if not booking_id or not isinstance(scores, list) or not scores:
        return jsonify({"error": "Booking ID and scores are required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute(
            """
            SELECT b.id, b.examination_id, b.status
            FROM bookings b
            JOIN slots s ON b.slot_id = s.id
            WHERE b.id = ? AND s.examiner_id = ?
            """,
            (booking_id, examiner_id)
        )
        booking = cursor.fetchone()

        if not booking:
            conn.rollback()
            return jsonify({"error": "Booking not found"}), 404

        if booking["status"] != "booked":
            conn.rollback()
            return jsonify({"error": "Student does not have an active booking"}), 400

        cursor.execute(
            "SELECT id FROM evaluations WHERE booking_id = ?",
            (booking_id,)
        )
        existing_evaluation = cursor.fetchone()

        if existing_evaluation:
            conn.rollback()
            return jsonify({"error": "Evaluation already exists"}), 409

        cursor.execute(
            """
            SELECT id, maximum_marks FROM rubrics WHERE examination_id = ?
            """,
            (booking["examination_id"],)
        )
        rubrics = cursor.fetchall()

        if not rubrics:
            conn.rollback()
            return jsonify({"error": "No rubrics found for this examination"}), 400

        rubric_marks = {}

        for rubric in rubrics:
            rubric_marks[rubric["id"]] = rubric["maximum_marks"]

        total_marks = 0
        submitted_rubrics = set()

        for score in scores:
            rubric_id = score.get("rubric_id")
            marks = score.get("marks_obtained")

            if rubric_id is None or marks is None:
                conn.rollback()
                return jsonify({"error": "Rubric ID and marks are required"}), 400

            if isinstance(marks, bool) or not isinstance(marks, (int, float)):
                conn.rollback()
                return jsonify({"error": "Marks must be a number"}), 400

            if rubric_id not in rubric_marks:
                conn.rollback()
                return jsonify({"error": "Invalid rubric ID"}), 400

            if rubric_id in submitted_rubrics:
                conn.rollback()
                return jsonify({"error": "Duplicate rubric ID"}), 400

            if marks < 0 or marks > rubric_marks[rubric_id]:
                conn.rollback()
                return jsonify({
                    "error": "Marks exceed the rubric's maximum marks"
                }), 400

            submitted_rubrics.add(rubric_id)
            total_marks += marks

        if len(submitted_rubrics) != len(rubrics):
            conn.rollback()
            return jsonify({"error": "Marks are required for every rubric"}), 400

        cursor.execute(
            """
            INSERT INTO evaluations (booking_id, examiner_id, total_marks, remarks, evaluation_date, status) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, 'pending')
            """,
            (booking_id, examiner_id, total_marks, remarks)
        )

        evaluation_id = cursor.lastrowid

        for score in scores:
            cursor.execute(
                """
                INSERT INTO evaluation_scores
                (evaluation_id, rubric_id, marks_obtained)
                VALUES (?, ?, ?)
                """,
                (
                    evaluation_id,
                    score["rubric_id"],
                    score["marks_obtained"]
                )
            )

        conn.commit()

        return jsonify({
            "message": "Evaluation created successfully",
            "evaluation_id": evaluation_id,
            "total_marks": total_marks,
            "status": "pending"
        }), 201

    except sqlite3.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Evaluation already exists"}), 409

    finally:
        conn.close()


# update pending evaluation
@examiner_bp.route("/evaluations/<int:evaluation_id>", methods=["PUT"])
@role_required("examiner")
def update_evaluation(evaluation_id):
    examiner_id = int(get_jwt_identity())
    data = request.get_json()

    remarks = data.get("remarks", "")
    scores = data.get("scores")

    if not isinstance(scores, list) or not scores:
        return jsonify({"error": "Scores are required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute(
            """
            SELECT ev.id, ev.status, b.examination_id
            FROM evaluations ev
            JOIN bookings b ON ev.booking_id = b.id
            JOIN slots s ON b.slot_id = s.id
            WHERE ev.id = ? AND ev.examiner_id = ? AND s.examiner_id = ?
            """,
            (evaluation_id, examiner_id, examiner_id)
        )
        evaluation = cursor.fetchone()

        if not evaluation:
            conn.rollback()
            return jsonify({"error": "Evaluation not found"}), 404

        if evaluation["status"] != "pending":
            conn.rollback()
            return jsonify({"error": "Only pending evaluations can be updated"}), 400

        cursor.execute(
            """
            SELECT id, maximum_marks FROM rubrics WHERE examination_id = ?
            """,
            (evaluation["examination_id"],)
        )
        rubrics = cursor.fetchall()

        rubric_marks = {}

        for rubric in rubrics:
            rubric_marks[rubric["id"]] = rubric["maximum_marks"]

        total_marks = 0
        submitted_rubrics = set()

        for score in scores:
            rubric_id = score.get("rubric_id")
            marks = score.get("marks_obtained")

            if rubric_id is None or marks is None:
                conn.rollback()
                return jsonify({"error": "Rubric ID and marks are required"}), 400

            if isinstance(marks, bool) or not isinstance(marks, (int, float)):
                conn.rollback()
                return jsonify({"error": "Marks must be a number"}), 400

            if rubric_id not in rubric_marks:
                conn.rollback()
                return jsonify({"error": "Invalid rubric ID"}), 400

            if rubric_id in submitted_rubrics:
                conn.rollback()
                return jsonify({"error": "Duplicate rubric ID"}), 400

            if marks < 0 or marks > rubric_marks[rubric_id]:
                conn.rollback()
                return jsonify({"error": "Invalid marks"}), 400

            submitted_rubrics.add(rubric_id)
            total_marks += marks

        if len(submitted_rubrics) != len(rubrics):
            conn.rollback()
            return jsonify({"error": "Marks are required for every rubric"}), 400

        cursor.execute(
            "DELETE FROM evaluation_scores WHERE evaluation_id = ?",
            (evaluation_id,)
        )

        for score in scores:
            cursor.execute(
                """
                INSERT INTO evaluation_scores (evaluation_id, rubric_id, marks_obtained) VALUES (?, ?, ?)
                """,
                (
                    evaluation_id,
                    score["rubric_id"],
                    score["marks_obtained"]
                )
            )

        cursor.execute(
            """
            UPDATE evaluations SET total_marks = ?, remarks = ? WHERE id = ?
            """,
            (total_marks, remarks, evaluation_id)
        )

        conn.commit()

        return jsonify({
            "message": "Evaluation updated successfully",
            "total_marks": total_marks
        }), 200

    finally:
        conn.close()


# submit evaluation
@examiner_bp.route("/evaluations/<int:evaluation_id>/submit", methods=["PATCH"])
@role_required("examiner")
def submit_evaluation(evaluation_id):
    examiner_id = int(get_jwt_identity())

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT ev.id, ev.status, ev.booking_id
            FROM evaluations ev
            JOIN bookings b ON ev.booking_id = b.id
            JOIN slots s ON b.slot_id = s.id
            WHERE ev.id = ? AND ev.examiner_id = ? AND s.examiner_id = ?
            """,
            (evaluation_id, examiner_id, examiner_id)
        )
        evaluation = cursor.fetchone()

        if not evaluation:
            return jsonify({"error": "Evaluation not found"}), 404

        if evaluation["status"] != "pending":
            return jsonify({"error": "Evaluation is already submitted"}), 400

        cursor.execute(
            """ UPDATE evaluations SET status = 'submitted' WHERE id = ?
            """,
            (evaluation_id,)
        )

        cursor.execute(
            """ UPDATE bookings SET status = 'completed' WHERE id = ?
            """,
            (evaluation["booking_id"],)
        )

        conn.commit()
        cache_clear(['admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({"message": "Evaluation submitted successfully"}), 200

    finally:
        conn.close()


# mark examination as completed
@examiner_bp.route("/exams/<int:exam_id>/complete",methods=["PATCH"])
@role_required("examiner")
def complete_examiner_exam(exam_id):
    examiner_id = int(get_jwt_identity())

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT id FROM examination_examiners WHERE examination_id = ? AND examiner_id = ?
            """,
            (exam_id, examiner_id)
        )
        assignment = cursor.fetchone()

        if not assignment:
            return jsonify({"error": "Examination not assigned to you"}), 403

        cursor.execute(
            """
            SELECT COUNT(*) AS total FROM bookings
            WHERE examination_id = ? AND status = 'booked'
            """,
            (exam_id,)
        )
        pending_bookings = cursor.fetchone()["total"]

        if pending_bookings > 0:
            return jsonify({
                "error": "Complete all booked students before completing the exam"
            }), 400

        cursor.execute(
            """
            UPDATE slots
            SET status = 'completed', available_seats = 0
            WHERE examination_id = ? AND status != 'cancelled'
            """,
            (exam_id,)
        )


        cursor.execute(
            """
            UPDATE examinations SET status = 'completed' WHERE id = ?
            """,
            (exam_id,)
        )

        conn.commit()
        cache_clear(['admin:examinations:*', 'student:examinations:list:*', 'examiner:examinations:*', 'admin:schedules:list:*', 'examiner:schedules:list:*', 'student:schedules:available:*'])

        return jsonify({"message": "Examination marked as completed"}), 200

    finally:
        conn.close()
