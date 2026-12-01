
from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY environment variable is missing")


# Database connection
def get_db_connection():
    conn = sqlite3.connect("attendance.db")
    conn.row_factory = sqlite3.Row
    return conn


# Create database tables
def create_tables():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            roll_number TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            class_name TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            attendance_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            FOREIGN KEY (student_id) REFERENCES students (id)
        )
    """)

    conn.commit()
    conn.close()


# Home page
@app.route("/")
def home():
    return render_template("index.html")


# Student Registration
@app.route("/student-register", methods=["GET", "POST"])
def student_register():
    if request.method == "POST":
        name = request.form["name"].strip()
        roll_number = request.form["roll_number"].strip()
        password = request.form["password"]
        class_name = request.form["class_name"].strip()

        # Password ko hash karke save karna
        hashed_password = generate_password_hash(password)

        conn = get_db_connection()

        try:
            conn.execute(
                """
                INSERT INTO students
                (name, roll_number, password, class_name)
                VALUES (?, ?, ?, ?)
                """,
                (name, roll_number, hashed_password, class_name)
            )
            conn.commit()
            return "Registration successful!"

        except sqlite3.IntegrityError:
            return "Ye Roll Number pehle se registered hai."

        finally:
            conn.close()

    return render_template("student_register.html")


# Student Login and Attendance Summary
@app.route("/student-login", methods=["GET", "POST"])
def student_login():
    if request.method == "POST":
        roll_number = request.form["roll"].strip()
        password = request.form["password"]

        conn = get_db_connection()

        student = conn.execute(
            "SELECT * FROM students WHERE roll_number = ?",
            (roll_number,)
        ).fetchone()

        if student and check_password_hash(student["password"], password):
            session["student_id"] = student["id"]

            attendance_records = conn.execute("""
                SELECT subject, attendance_date, status
                FROM attendance
                WHERE student_id = ?
                ORDER BY attendance_date DESC, id DESC
            """, (student["id"],)).fetchall()

            approved_classes = conn.execute("""
                SELECT COUNT(*) AS total
                FROM attendance
                WHERE student_id = ? AND status = 'Approved'
            """, (student["id"],)).fetchone()["total"]

            rejected_classes = conn.execute("""
                SELECT COUNT(*) AS total
                FROM attendance
                WHERE student_id = ? AND status = 'Rejected'
            """, (student["id"],)).fetchone()["total"]

            conn.close()

            total_classes = approved_classes + rejected_classes

            percentage = (
                round(approved_classes / total_classes * 100, 2)
                if total_classes > 0 else 0
            )

            return render_template(
                "student_dashboard.html",
                student_name=student["name"],
                roll_number=student["roll_number"],
                class_name=student["class_name"],
                attendance_records=attendance_records,
                total_classes=total_classes,
                present_classes=approved_classes,
                absent_classes=rejected_classes,
                percentage=percentage
            )

        conn.close()
        return render_template(
    "student_login.html",
    error="Wrong Password or Roll Number!"
)

    return render_template("student_login.html")


@app.route("/student-dashboard")
def student_dashboard():
    if "student_id" not in session:
        return redirect(url_for("student_login"))

    conn = get_db_connection()

    student = conn.execute(
        "SELECT * FROM students WHERE id = ?",
        (session["student_id"],)
    ).fetchone()

    if student is None:
        conn.close()
        session.clear()
        return redirect(url_for("student_login"))

    attendance_records = conn.execute("""
        SELECT subject, attendance_date, status
        FROM attendance
        WHERE student_id = ?
        ORDER BY attendance_date DESC, id DESC
    """, (student["id"],)).fetchall()

    approved_classes = conn.execute("""
        SELECT COUNT(*) AS total
        FROM attendance
        WHERE student_id = ? AND status = 'Approved'
    """, (student["id"],)).fetchone()["total"]

    rejected_classes = conn.execute("""
        SELECT COUNT(*) AS total
        FROM attendance
        WHERE student_id = ? AND status = 'Rejected'
    """, (student["id"],)).fetchone()["total"]

    conn.close()

    total_classes = approved_classes + rejected_classes

    percentage = (
        round(approved_classes / total_classes * 100, 2)
        if total_classes else 0
    )

    return render_template(
        "student_dashboard.html",
        student_name=student["name"],
        roll_number=student["roll_number"],
        class_name=student["class_name"],
        attendance_records=attendance_records,
        total_classes=total_classes,
        present_classes=approved_classes,
        absent_classes=rejected_classes,
        percentage=percentage
    )

# Student sends an Attendance Request
@app.route("/attendance-request", methods=["POST"])
def attendance_request():
    if "student_id" not in session:
        return redirect(url_for("student_login"))

    attendance_date = request.form.get("attendance_date", "").strip()

    if not attendance_date:
        return "Please select an attendance date.", 400

    conn = get_db_connection()

    conn.execute("""
        INSERT INTO attendance
        (student_id, subject, attendance_date, status)
        VALUES (?, ?, ?, ?)
    """, (
        session["student_id"],
        "General",
        attendance_date,
        "Pending"
    ))

    conn.commit()
    conn.close()

    return redirect(url_for("student_dashboard"))


# Teacher views all Attendance Requests

# Teacher Dashboard - Har student sirf ek baar

@app.route("/teacher-dashboard")
def teacher_dashboard():
    if not session.get("teacher_logged_in"):
        return redirect(url_for("teacher_login"))

    conn = get_db_connection()

    requests = conn.execute("""
        SELECT
            attendance.id,
            students.id AS student_id,
            students.name,
            students.roll_number,
            students.class_name,
            attendance.attendance_date,
            attendance.status
        FROM attendance
        JOIN students
            ON students.id = attendance.student_id
        ORDER BY attendance.id DESC
    """).fetchall()

    conn.close()

    return render_template(
        "teacher_dashboard.html",
        requests=requests
    )
# Teacher clicks a student to view full attendance
@app.route("/teacher-student/<int:student_id>")
def teacher_student_attendance(student_id):
    if not session.get("teacher_logged_in"):
        return redirect(url_for("teacher_login"))

    conn = get_db_connection()

    student = conn.execute("""
        SELECT id, name, roll_number, class_name
        FROM students
        WHERE id = ?
    """, (student_id,)).fetchone()

    if student is None:
        conn.close()
        return "Student not found", 404

    attendance_records = conn.execute("""
        SELECT id, subject, attendance_date, status
        FROM attendance
        WHERE student_id = ?
        ORDER BY attendance_date DESC, id DESC
    """, (student_id,)).fetchall()

    counts = conn.execute("""
        SELECT
            COUNT(*) AS total_requests,
            SUM(CASE WHEN status = 'Approved'
                THEN 1 ELSE 0 END) AS approved_count,
            SUM(CASE WHEN status = 'Rejected'
                THEN 1 ELSE 0 END) AS rejected_count,
            SUM(CASE WHEN status = 'Pending'
                THEN 1 ELSE 0 END) AS pending_count
        FROM attendance
        WHERE student_id = ?
    """, (student_id,)).fetchone()

    conn.close()

    return render_template(
        "teacher_student_attendance.html",
        student=student,
        attendance_records=attendance_records,
        counts=counts
    )



# Teacher Approves or Rejects a Request
@app.route("/update-attendance", methods=["POST"])
def update_attendance():

    # Teacher Login Security
    if not session.get("teacher_logged_in"):
        return redirect(url_for("teacher_login"))

    attendance_id = request.form["attendance_id"]
    status = request.form["status"]

    if status not in ["Approved", "Rejected"]:
        return "Invalid status", 400

    conn = get_db_connection()

    conn.execute(
        """
        UPDATE attendance
        SET status = ?
        WHERE id = ?
        """,
        (status, attendance_id)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("teacher_dashboard"))
# Teacher Login page


@app.route("/teacher-login", methods=["GET", "POST"])
def teacher_login():
    error = None

    if request.method == "POST":
        teacher_id = request.form["teacher_id"].strip()
        password = request.form["password"]

        if (
    teacher_id == os.environ.get("TEACHER_ID")
    and password == os.environ.get("TEACHER_PASSWORD")
):
            session["teacher_logged_in"] = True
            return redirect(url_for("teacher_dashboard"))
        else:
            error = "Wrong ID or Password. Please try again."

    return render_template("teacher_login.html", error=error)



@app.route("/teacher-logout")
def teacher_logout():
    session.pop("teacher_logged_in", None)
    return redirect(url_for("teacher_login"))


# Admin Login page


@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    error = None

    if request.method == "POST":
        admin_id = request.form["admin_id"].strip()
        password = request.form["password"]
        if (
    admin_id == os.environ.get("ADMIN_ID")
    and password == os.environ.get("ADMIN_PASSWORD")
):
            session["admin_logged_in"] = True
            return redirect(url_for("admin_dashboard"))
        else:
            error = "Wrong ID or Password. Please try again."

    return render_template("admin_login.html", error=error)





@app.route("/admin-dashboard")
def admin_dashboard():
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login"))

    search = request.args.get("search", "").strip()

    conn = get_db_connection()

    students = conn.execute("""
        SELECT id, name, roll_number, class_name
        FROM students
        WHERE name LIKE ? OR roll_number LIKE ?
        ORDER BY name
    """, (f"%{search}%", f"%{search}%")).fetchall()

    conn.close()

    return render_template(
        "admin_dashboard.html",
        students=students,
        search=search
        )
@app.route("/logout")
def logout():
    session.pop("student_logged_in", None)
    session.pop("student_id", None)
    return redirect(url_for("student_login"))


@app.route("/admin-logout")
def admin_logout():
    session.pop("admin_logged_in", None)
    return redirect(url_for("admin_login"))

@app.route("/delete-student/<int:student_id>", methods=["POST"])
def delete_student(student_id):
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login"))

    conn = get_db_connection()

    student = conn.execute(
        "SELECT id FROM students WHERE id = ?",
        (student_id,)
    ).fetchone()

    if student is None:
        conn.close()
        return "Student nahi mila.", 404

    conn.execute(
        "DELETE FROM attendance WHERE student_id = ?",
        (student_id,)
    )

    conn.execute(
        "DELETE FROM students WHERE id = ?",
        (student_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("admin_dashboard"))

# Run the application
create_tables()

if __name__ == "__main__":
    app.run(debug=True)

