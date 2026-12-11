
PRAGMA foreign_keys = ON;

-- 1. Unified users table
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin', 'examiner', 'student')),
    phone TEXT,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. Examiner profiles
CREATE TABLE IF NOT EXISTS examiner_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE,
    department TEXT,
    designation TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 3. Courses
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT NOT NULL UNIQUE,
    course_name TEXT NOT NULL,
    description TEXT,
    status TEXT DEFAULT 'active'
        CHECK(status IN ('active', 'inactive')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 4. Examinations
CREATE TABLE IF NOT EXISTS examinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id INTEGER NOT NULL,
    examination_name TEXT NOT NULL,
    examination_type TEXT NOT NULL
        CHECK(examination_type IN ('Viva', 'Practical', 'Project Demo', 'Assessment')),
    duration INTEGER NOT NULL,
    maximum_marks REAL NOT NULL,
    slot_creation_start TEXT,
    slot_creation_end TEXT,
    slot_booking_start TEXT,
    slot_booking_end TEXT,
    status TEXT DEFAULT 'draft'
        CHECK(status IN ('draft', 'slot_creation', 'booking_open', 'closed', 'completed')),
    instructions TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (course_id) REFERENCES courses(id)
);

-- 5. Examiners assigned to examinations
CREATE TABLE IF NOT EXISTS examination_examiners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    examination_id INTEGER NOT NULL,
    examiner_id INTEGER NOT NULL,
    UNIQUE(examination_id, examiner_id),
    FOREIGN KEY (examination_id) REFERENCES examinations(id) ON DELETE CASCADE,
    FOREIGN KEY (examiner_id) REFERENCES users(id)
);

-- 6. Examination rubrics
CREATE TABLE IF NOT EXISTS rubrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    examination_id INTEGER NOT NULL,
    criterion_name TEXT NOT NULL,
    maximum_marks REAL NOT NULL,
    weightage REAL DEFAULT 0,
    description TEXT,
    FOREIGN KEY (examination_id) REFERENCES examinations(id) ON DELETE CASCADE
);

-- 7. Examination slots
CREATE TABLE IF NOT EXISTS slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    examination_id INTEGER NOT NULL,
    examiner_id INTEGER NOT NULL,
    examination_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    maximum_capacity INTEGER NOT NULL,
    available_seats INTEGER NOT NULL,
    status TEXT DEFAULT 'available'
        CHECK(status IN ('available', 'full', 'cancelled', 'completed')),
    meeting_link TEXT,
    FOREIGN KEY (examination_id) REFERENCES examinations(id),
    FOREIGN KEY (examiner_id) REFERENCES users(id),
    CHECK(maximum_capacity > 0),
    CHECK(available_seats >= 0 AND available_seats <= maximum_capacity)
);

-- 8. Student bookings
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    examination_id INTEGER NOT NULL,
    slot_id INTEGER NOT NULL,
    booking_date TEXT DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'booked'
        CHECK(status IN ('booked', 'cancelled', 'completed')),
    UNIQUE(student_id, examination_id),
    FOREIGN KEY (student_id) REFERENCES users(id),
    FOREIGN KEY (examination_id) REFERENCES examinations(id),
    FOREIGN KEY (slot_id) REFERENCES slots(id)
);

-- 9. Evaluations
CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL UNIQUE,
    examiner_id INTEGER NOT NULL,
    total_marks REAL NOT NULL,
    remarks TEXT,
    evaluation_date TEXT DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'pending'
        CHECK(status IN ('pending', 'submitted', 'published')),
    FOREIGN KEY (booking_id) REFERENCES bookings(id),
    FOREIGN KEY (examiner_id) REFERENCES users(id)
);

-- 10. Individual rubric scores
CREATE TABLE IF NOT EXISTS evaluation_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evaluation_id INTEGER NOT NULL,
    rubric_id INTEGER NOT NULL,
    marks_obtained REAL NOT NULL,
    UNIQUE(evaluation_id, rubric_id),
    FOREIGN KEY (evaluation_id) REFERENCES evaluations(id) ON DELETE CASCADE,
    FOREIGN KEY (rubric_id) REFERENCES rubrics(id)
);

-- Email reminder delivery tracking
CREATE TABLE IF NOT EXISTS email_reminder_deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    examination_id INTEGER NOT NULL,
    reminder_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'retryable', 'sent', 'failed')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count >= 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_attempt_at TEXT,
    sent_at TEXT,
    error_detail TEXT,
    UNIQUE(student_id, examination_id, reminder_date),
    FOREIGN KEY (student_id) REFERENCES users(id),
    FOREIGN KEY (examination_id) REFERENCES examinations(id)
);

-- Private student history CSV exports
CREATE TABLE IF NOT EXISTS student_history_exports (
    job_id TEXT PRIMARY KEY,
    student_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'processing', 'completed', 'failed')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    expires_at TEXT NOT NULL,
    file_name TEXT,
    error_detail TEXT,
    notification_status TEXT NOT NULL DEFAULT 'pending'
        CHECK(notification_status IN ('pending', 'sending', 'sent', 'failed')),
    FOREIGN KEY (student_id) REFERENCES users(id)
);

-- Useful indexes
CREATE INDEX IF NOT EXISTS idx_examinations_course
ON examinations(course_id);

CREATE INDEX IF NOT EXISTS idx_slots_examination
ON slots(examination_id);

CREATE INDEX IF NOT EXISTS idx_bookings_student
ON bookings(student_id);

CREATE INDEX IF NOT EXISTS idx_bookings_slot
ON bookings(slot_id);

CREATE INDEX IF NOT EXISTS idx_evaluations_booking
ON evaluations(booking_id);

CREATE INDEX IF NOT EXISTS idx_history_exports_expiry
ON student_history_exports(expires_at);
