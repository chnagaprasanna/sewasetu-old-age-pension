# -*- coding: utf-8 -*-
"""
Sewa Setu - Old Age Pension Portal
Government of Purvanchal, Department of Social Welfare

Developed by: Netlink Infosolutions Pvt Ltd (2023)
Maintenance contract ended 31/01/2026.
"""

import os
import re
import io
import csv
import random
import hashlib
import secrets
import configparser
import hmac
from datetime import datetime, date, timedelta
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash

import requests
import psycopg2
from flask import (Flask, request, session, redirect, url_for, render_template,
                   flash, send_file, abort, jsonify, g)
from fpdf import FPDF

from flask_wtf.csrf import CSRFProtect


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

config = configparser.ConfigParser()
config.read(os.path.join(BASE_DIR, "config", "app.ini"))

app = Flask(__name__)
# Configure these through the deployment environment. Never ship a known session
# signing key or a working default administrator credential.

secret_key = os.environ.get("SEWA_SECRET_KEY")

if not secret_key:
    raise RuntimeError(
        "SEWA_SECRET_KEY must be configured before starting Sewa Setu."
    )

app.config["SECRET_KEY"] = secret_key


app.config["PERMANENT_SESSION_LIFETIME"] = 300
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

csrf = CSRFProtect(app)

def make_ack_token(app_id, mobile):
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"])
    return serializer.dumps(
        {"app_id": app_id, "mobile": mobile},
        salt="ack-download"
    )


ADMIN_USERNAME = os.environ.get("SEWA_ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.environ.get("SEWA_ADMIN_PASSWORD", "")

SMS_GATEWAY_URL = os.environ.get("SMS_GATEWAY_URL", config.get("app", "sms_gateway_url"))

OTP_VALIDITY_SECONDS = config.getint("app", "otp_validity_seconds")
UPLOAD_DIR = config.get("app", "upload_dir")
SCHEME_DEADLINE = datetime.strptime(config.get("pension", "scheme_deadline"),
                                    "%Y-%m-%d %H:%M")
MIN_AGE = config.getint("pension", "min_age")
SLA_DAYS = config.getint("pension", "sla_days")

BLOCKS = ["Sonari", "Rajapara", "Dhemaji Pathar", "Borgaon", "Namti", "Khelua"]

import logging
_logdir = "/var/log/sewasetu"
try:
    os.makedirs(_logdir, exist_ok=True)
    _fh = logging.FileHandler(os.path.join(_logdir, "sewasetu-app.log"))
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s in app: %(message)s"))
    app.logger.addHandler(_fh)
    app.logger.setLevel(logging.INFO)
except Exception:
    pass


def get_db():
    conn = psycopg2.connect(

        host=os.environ.get(
          "SEWA_DB_HOST",
          config.get("database", "host")
        ),
        port=config.get("database", "port"),
        dbname=os.environ.get(     "SEWA_DB_NAME",     config.get("database", "name") ),
        user=config.get("database", "user"),
        password=os.environ.get("SEWA_DB_PASSWORD"),
        connect_timeout=5,
    )
    # Track every connection opened in this request. The explicit close() calls
    # remain valid, while teardown handles exceptions that previously leaked
    # connections until PostgreSQL refused new clients.
    try:
        if not hasattr(g, "_sewasetu_db_connections"):
            g._sewasetu_db_connections = []
        g._sewasetu_db_connections.append(conn)
    except RuntimeError:
        # get_db may be used outside a Flask request in maintenance tooling.
        pass
    return conn


@app.teardown_request
def close_request_db_connections(exception=None):
    for conn in getattr(g, "_sewasetu_db_connections", []):
        try:
            if not conn.closed:
                if exception is not None:
                    conn.rollback()
                conn.close()
        except Exception:
            app.logger.exception("failed to close request database connection")


def sanitize(value, maxlen=100):
    # The database column is VARCHAR(100), so apply the limit in Unicode
    # characters, not UTF-8 bytes. Byte truncation corrupts Indian-language names.
    if value is None:
        return ""
    return value.strip()[:maxlen]


def hash_password(password):
    """Generate a salted password hash for new or reset passwords."""
    return generate_password_hash(password, method="pbkdf2:sha256:600000")


def verify_password(stored_hash, password):
    """Verify a new Werkzeug hash or a legacy SHA-256 hash."""
    if not isinstance(stored_hash, str):
        return False, False

    if stored_hash.startswith(("pbkdf2:", "scrypt:")):
        try:
            return check_password_hash(stored_hash, password), False
        except (ValueError, TypeError):
            return False, False

    # Legacy hashes were stored as 64-character SHA-256 hex strings.
    if re.fullmatch(r"[0-9a-f]{64}", stored_hash):
        legacy_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
        return hmac.compare_digest(stored_hash, legacy_hash), True

    return False, False



def send_sms(mobile, text):
    try:
        response = requests.post(
            SMS_GATEWAY_URL + "/api/send",
            json={"to": mobile, "text": text},
            timeout=5,
        )
        response.raise_for_status()

        try:
            result = response.json()
        except ValueError:
            app.logger.error("SMS gateway returned invalid JSON")
            return False

        if (
            not isinstance(result, dict)
            or result.get("status") != "queued"
            or "id" not in result
        ):
            app.logger.error("SMS gateway did not confirm queuing")
            return False

        return True

    except requests.RequestException:
        app.logger.exception("SMS gateway request failed")
        return False



def deadline_remaining():
    delta = SCHEME_DEADLINE - datetime.now()
    if delta.total_seconds() <= 0:
        return None
    return int(delta.total_seconds() // 3600)


def new_application_no():
    return "SSP" + datetime.now().strftime("%y") + str(random.randint(100000, 999999))


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html", hours_left=deadline_remaining())


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/__gateway/", defaults={"subpath": ""})
@app.route("/__gateway/<path:subpath>")
def gateway_proxy(subpath):
    # Convenience proxy to the internal SMS gateway, so the OTP inbox is reachable
    # on the main site without opening a second port on the host. The gateway
    # itself runs only on the internal network.
    try:
        r = requests.get(SMS_GATEWAY_URL + "/" + subpath,
                         params=request.args, timeout=5)
        return (r.content, r.status_code,
                {"Content-Type": r.headers.get("Content-Type", "text/html")})
    except Exception as e:
        return ("SMS gateway unreachable: %s" % e, 502)


# ---------------------------------------------------------------------------
# Application flow: mobile -> OTP -> form steps -> upload -> declaration
# ---------------------------------------------------------------------------


@app.route("/apply", methods=["GET", "POST"])
def apply():
    if deadline_remaining() is None:
        flash("The application window for this scheme has closed.")
        return redirect(url_for("index"))

    if request.method == "POST":
        mobile = request.form.get("mobile", "").strip()
        captcha = request.form.get("captcha", "").strip()
        expected_captcha = session.get("captcha_answer")

        if (
            expected_captcha is None
            or not captcha.isdigit()
            or int(captcha) != expected_captcha
        ):
            flash("Please solve the security check correctly.")
            return render_template("apply.html", captcha_q=make_captcha())

        if len(mobile) != 10 or not mobile.isdigit():
            flash("Enter a valid 10-digit mobile number.")
            return render_template("apply.html", captcha_q=make_captcha())

        # Check for an existing application before sending an OTP.
        conn = get_db()

        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT 1 FROM applications WHERE mobile = %s LIMIT 1",
                (mobile,)
            )
            application_exists = cur.fetchone() is not None
        finally:
            cur.close()
            conn.close()

        if application_exists:
            return render_template("duplicate_application.html")


        session.pop("captcha_answer", None)
        code = str(random.randint(100000, 999999))

        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO otps (mobile, code, created_at) VALUES (%s, %s, %s)",
                (mobile, code, datetime.now())
            )
            conn.commit()
        finally:
            cur.close()
            conn.close()

        send_sms(
            mobile,
            "Your Sewa Setu OTP is %s. Valid for 5 minutes." % code
        )
        session.permanent = True
        session["apply_mobile"] = mobile
        return redirect(url_for("verify"))

    return render_template("apply.html", captcha_q=make_captcha())


def make_captcha():
    a, b = random.randint(1, 9), random.randint(1, 9)
    session["captcha_answer"] = a + b
    return "%d + %d" % (a, b)


@app.route("/verify", methods=["GET", "POST"])
def verify():
    mobile = session.get("apply_mobile")
    if not mobile:
        return redirect(url_for("apply"))
    if request.method == "POST":
        code = request.form.get("otp", "").strip()
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT code, created_at FROM otps WHERE mobile = %s "
                    "ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
        cur.close(); conn.close()
        if row and row[0] == code:
            age = (datetime.now() - row[1]).total_seconds()
            if age > OTP_VALIDITY_SECONDS:
                app.logger.warning("otp expired mobile=%s age=%ds" % (mobile, int(age)))
                flash("OTP expired. Please request a new OTP.")
                return redirect(url_for("apply"))
            session["verified_mobile"] = mobile
            return redirect(url_for("form_step", step=1))
        flash("Invalid OTP.")
    return render_template("verify.html", mobile=mobile)




@app.route("/form/<int:step>", methods=["GET", "POST"])
def form_step(step):
    if not session.get("verified_mobile"):
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))

    if step not in (1, 2, 3):
        abort(404)

    data = session.get("form_data", {})

    if request.method == "POST":
        for key, value in request.form.items():
            data[key] = value

        session["form_data"] = data
        errors = []

        if step == 1:
            name = data.get("applicant_name", "").strip()
            dob_raw = data.get("dob", "").strip()
            marital_status = data.get("marital_status", "").strip().lower()

            if not name:
                errors.append("Enter the applicant's full name.")

            dob = None
            try:
                dob = datetime.strptime(dob_raw, "%d/%m/%Y").date()
            except ValueError:
                dob = None

            if dob is None:
                errors.append(
                    "Enter a valid date of birth in DD/MM/YYYY format."
                )
            else:
                today = date.today()
                age = today.year - dob.year - (
                    (today.month, today.day) < (dob.month, dob.day)
                )

                if age < MIN_AGE:
                    errors.append(
                        "You must be at least %d years old to apply."
                        % MIN_AGE
                    )

                if dob > today:
                    errors.append("Date of birth cannot be in the future.")

            if marital_status in ("married", "widowed"):
                if not data.get("husband_name", "").strip():
                    errors.append("Enter your husband's name.")

                if not data.get("husband_employer", "").strip():
                    errors.append("Enter your husband's employer.")

        elif step == 2:
            if not data.get("village", "").strip():
                errors.append("Enter your village or town.")

            selected_block = data.get("block", "").strip()
            if not selected_block:
                errors.append("Select your block.")
            elif selected_block not in BLOCKS:
                errors.append("Select a valid block from the list.")

        elif step == 3:
            bank_account = data.get("bank_account", "").strip()
            ifsc = data.get("ifsc", "").strip().upper()

            if not bank_account:
                errors.append("Enter the bank account number.")

            if not ifsc:
                errors.append("Enter the bank IFSC code.")
            elif not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
                errors.append(
                    "Enter a valid 11-character IFSC code, "
                    "such as ABCD0123456."
                )

            data["ifsc"] = ifsc
            session["form_data"] = data

        if errors:
            for error in errors:
                flash(error)

            return render_template(
                "form_step%d.html" % step,
                data=data,
                blocks=BLOCKS
            ), 200

        if step < 3:
            return redirect(url_for("form_step", step=step + 1))

        return redirect(url_for("upload"))

    return render_template(
        "form_step%d.html" % step,
        data=data,
        blocks=BLOCKS
    )


@app.route("/upload", methods=["GET", "POST"])
def upload():
    if not session.get("verified_mobile"):
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))
    if request.method == "POST":
        f = request.files.get("document")
        if f is None or f.filename == "":
            flash("Please choose a PDF document to upload.")
            return render_template("upload.html")
        filename = f.filename.lower()
        content = f.read()
        if not filename.endswith(".pdf") or not content.startswith(b"%PDF-"):
            flash("Please upload a valid PDF document.")
            return render_template("upload.html")
        if len(content) > 102400:
            flash("The PDF must be 100 KB or smaller.")
            return render_template("upload.html")
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        path = os.path.join(UPLOAD_DIR, "%s_%s" % (session["verified_mobile"], filename))
        with open(path, "wb") as out:
            out.write(content)
        session["doc_path"] = path
        return redirect(url_for("declaration"))
    return render_template("upload.html")


@app.route("/declaration", methods=["GET", "POST"])
def declaration():
    if not session.get("verified_mobile"):
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))
    if request.method == "POST":
        return handle_submission()
    return render_template("declaration.html")



def handle_submission():
    mobile = session.get("verified_mobile")
    data = session.get("form_data", {})
    doc_path = session.get("doc_path", "")

    name = sanitize(data.get("applicant_name", ""))
    village = data.get("village", "").strip()
    block = data.get("block", "").strip()
    gender = data.get("gender", "")
    marital = data.get("marital_status", "").strip()
    husband_name = data.get("husband_name", "").strip()
    husband_employer = data.get("husband_employer", "").strip()
    bank_account = data.get("bank_account", "").strip()
    ifsc = data.get("ifsc", "").strip().upper()
    dob_raw = data.get("dob", "").strip()

    # Step 1 validation
    if not name:
        flash("Enter the applicant's full name.")
        return redirect(url_for("form_step", step=1))

    if not dob_raw:
        flash("Enter your date of birth.")
        return redirect(url_for("form_step", step=1))

    if marital.strip().lower() in ("married", "widowed"):
        if not husband_name:
            flash("Enter your husband's name.")
            return redirect(url_for("form_step", step=1))

        if not husband_employer:
            flash("Enter your husband's employer.")
            return redirect(url_for("form_step", step=1))

    dob = None
    try:
        dob = datetime.strptime(dob_raw, "%d/%m/%Y").date()

    except ValueError:
        dob = None

    if dob is None:
        flash("Enter a valid date of birth in DD/MM/YYYY format.")
        return redirect(url_for("form_step", step=1))

    today = date.today()

    if dob > today:
        flash("Date of birth cannot be in the future.")
        return redirect(url_for("form_step", step=1))

    age = today.year - dob.year - (
        (today.month, today.day) < (dob.month, dob.day)
    )

    if age < MIN_AGE:
        flash(
            "You must be at least %d years old to apply." % MIN_AGE
        )
        return redirect(url_for("form_step", step=1))

    # Step 2 validation
    if not village:
        flash("Enter your village or town.")
        return redirect(url_for("form_step", step=2))

    if not block:
        flash("Select your block.")
        return redirect(url_for("form_step", step=2))

    if block not in BLOCKS:
        flash("Select a valid block from the list.")
        return redirect(url_for("form_step", step=2))

    # Step 3 validation
    if not bank_account:
        flash("Enter the bank account number.")
        return redirect(url_for("form_step", step=3))

    if not ifsc:
        flash("Enter the bank IFSC code.")
        return redirect(url_for("form_step", step=3))

    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
        flash("Enter a valid 11-character bank IFSC code.")
        return redirect(url_for("form_step", step=3))

    # Uploaded document validation
    if not doc_path or not os.path.isfile(doc_path):
        flash("Please upload your PDF document before submitting.")
        return redirect(url_for("upload"))

    # Check file signature and size again before final submission.
    try:
        with open(doc_path, "rb") as uploaded_file:
            pdf_header = uploaded_file.read(5)

        if pdf_header != b"%PDF-":
            flash("The uploaded document is not a valid PDF.")
            return redirect(url_for("upload"))

        if os.path.getsize(doc_path) > 102400:
            flash("The PDF must be 100 KB or smaller.")
            return redirect(url_for("upload"))
    except OSError:
        app.logger.exception("Unable to validate uploaded document")
        flash("Unable to access the uploaded document. Please upload it again.")
        return redirect(url_for("upload"))

    # Scheme deadline validation
    if datetime.now() > SCHEME_DEADLINE:
        flash("The application deadline has passed.")
        return redirect(url_for("index"))

    if not mobile:
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute(
            "SELECT count(*) FROM applications WHERE mobile = %s",
            (mobile,)
        )

        if cur.fetchone()[0] > 0:
            flash(
                "An application already exists for this mobile number. "
                "Duplicate applications are not permitted."
            )
            return redirect(url_for("index"))

        app_no = new_application_no()

        cur.execute(
            """INSERT INTO applications
               (application_no, applicant_name, mobile, dob, gender,
                marital_status, husband_name, husband_employer, village,
                block, bank_account, ifsc, doc_path, status, submitted_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING',%s)
               RETURNING id""",
            (
                app_no, name, mobile, dob, gender, marital,
                husband_name, husband_employer, village, block,
                bank_account, ifsc, doc_path, datetime.now()
            )
        )

        new_id = cur.fetchone()[0]

        # Preserve the existing portal account behavior.
        portal_pass = dob.strftime("%d%m%Y")

        cur.execute(
            "SELECT count(*) FROM portal_users WHERE mobile = %s",
            (mobile,)
        )

        if cur.fetchone()[0] == 0:
            cur.execute(
                "INSERT INTO portal_users (mobile, password_hash) "
                "VALUES (%s,%s)",
                (mobile, hash_password(portal_pass))
            )

        conn.commit()

        app.logger.info(
            "generating acknowledgment pdf application=%d" % new_id
        )

        pdf_bytes = generate_acknowledgment(cur, new_id)
        ack_dir = os.path.join(UPLOAD_DIR, "ack")
        os.makedirs(ack_dir, exist_ok=True)

        with open(os.path.join(ack_dir, "%d.pdf" % new_id), "wb") as out:
            out.write(pdf_bytes)

    except Exception:
        conn.rollback()
        app.logger.exception("Application submission failed")
        flash("We could not submit your application. Please try again.")
        return redirect(url_for("declaration"))

    finally:
        cur.close()
        conn.close()

    ack_token = make_ack_token(new_id, mobile)

    session.pop("form_data", None)
    session.pop("doc_path", None)
    session.pop("verified_mobile", None)

    send_sms(
        mobile,
        "Sewa Setu: application %s received. Track at the status portal "
        "with mobile no. and password (DOB as DDMMYYYY)." % app_no
    )

    return render_template(
        "confirmation.html",
        app_no=app_no,
        app_id=new_id,
        ack_token=ack_token
    )


def generate_acknowledgment(cur, app_id):
    cur.execute("SELECT application_no, applicant_name, mobile, dob, village, block, "
                "bank_account, ifsc, submitted_at, status FROM applications WHERE id = %s",
                (app_id,))
    row = cur.fetchone()
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "GOVERNMENT OF PURVANCHAL", ln=1, align="C")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, "Department of Social Welfare", ln=1, align="C")
    pdf.cell(0, 8, "Old Age Pension Scheme - Acknowledgment", ln=1, align="C")
    pdf.ln(4)
    # Two border lines achieve the same letterhead effect without thousands
    # of drawing operations on every submission.
    pdf.line(10, 282, 200, 282)
    pdf.line(10, 12, 200, 12)
    labels = ["Application No", "Applicant Name", "Mobile", "Date of Birth",
              "Village", "Block", "Bank Account", "IFSC", "Submitted At", "Status"]
    pdf.set_font("Helvetica", "", 10)
    for label, val in zip(labels, row):
        try:
            pdf.cell(60, 8, label, border=1)
            pdf.cell(0, 8, str(val), border=1, ln=1)
        except Exception:
            pdf.cell(0, 8, "?", border=1, ln=1)
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 9)
    pdf.multi_cell(0, 5, "This is a computer generated acknowledgment. Processing SLA "
                         "as per the Purvanchal Right to Public Services Act applies.")
    return bytes(pdf.output())


# ---------------------------------------------------------------------------
# Status portal (citizen login)
# ---------------------------------------------------------------------------


@app.route("/status", methods=["GET", "POST"])
def status_login():
    if request.method == "POST":
        mobile = request.form.get("mobile", "").strip()
        password = request.form.get("password", "")

        conn = get_db()
        cur = conn.cursor()

        try:
            cur.execute(
                "SELECT password_hash FROM portal_users WHERE mobile = %s",
                (mobile,),
            )
            row = cur.fetchone()

            valid_password = False

            if row:
                valid_password, is_legacy = verify_password(
                    row[0], password
                )

                # Upgrade a legacy SHA-256 hash after successful verification.
                if valid_password and is_legacy:
                    upgraded_hash = hash_password(password)

                    cur.execute(
                        """
                        UPDATE portal_users
                        SET password_hash = %s
                        WHERE mobile = %s AND password_hash = %s
                        """,
                        (upgraded_hash, mobile, row[0]),
                    )

                    # Don't authenticate if the stored password changed
                    # concurrently or the conditional update didn't succeed.
                    if cur.rowcount == 1:
                        conn.commit()
                    else:
                        conn.rollback()
                        valid_password = False

        finally:
            cur.close()
            conn.close()

        if valid_password:
            # Prevent a previous admin session from carrying over.
            session.clear()
            session["logged_in"] = True
            session["portal_mobile"] = mobile

            conn = get_db()
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    SELECT id
                    FROM applications
                    WHERE mobile = %s
                    ORDER BY submitted_at DESC
                    LIMIT 1
                    """,
                    (mobile,),
                )
                application = cur.fetchone()
            finally:
                cur.close()
                conn.close()

            if application:
                return redirect(
                    url_for("view_application", app_id=application[0])
                )

            flash("No application found for this mobile number.")
            return redirect(url_for("status_login"))

        flash("Invalid mobile number or password. Please try again.")

    return render_template("status_login.html")


@app.route("/application/<int:app_id>")
def view_application(app_id):
    is_admin = bool(session.get("admin"))
    if not is_admin and not (session.get("logged_in") and session.get("portal_mobile")):
        flash("Please login to view application status.")
        return redirect(url_for("status_login"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT application_no, applicant_name, mobile, dob, village, block, "
                "bank_account, ifsc, status, submitted_at, decided_at "
                "FROM applications WHERE id = %s", (app_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        abort(404)
    if not is_admin and row[2] != session.get("portal_mobile"):
        abort(403)
    return render_template("application.html", a=row, app_id=app_id)


@app.route("/ack-download/<token>")
def ack_download(token):
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"])

    try:
        payload = serializer.loads(
            token,
            salt="ack-download",
            max_age=300
        )
    except (BadSignature, SignatureExpired):
        abort(403)

    app_id = payload.get("app_id")
    mobile = payload.get("mobile")

    if not isinstance(app_id, int) or not isinstance(mobile, str):
        abort(403)

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT mobile FROM applications WHERE id = %s", (app_id,))
    owner = cur.fetchone()

    if not owner or owner[0] != mobile:
        cur.close()
        conn.close()
        abort(403)

    path = os.path.join(UPLOAD_DIR, "ack", "%d.pdf" % app_id)

    if os.path.exists(path):
        cur.close()
        conn.close()
        return send_file(path, mimetype="application/pdf")

    data = generate_acknowledgment(cur, app_id)
    cur.close()
    conn.close()
    return send_file(io.BytesIO(data), mimetype="application/pdf")




@app.route("/ack/<int:app_id>.pdf")
def ack_pdf(app_id):
    # Authorize against the owning mobile before serving either a cached PDF or
    # a freshly generated one. A predictable application ID is not a credential.
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT mobile FROM applications WHERE id = %s", (app_id,))
    owner = cur.fetchone()
    if not owner:
        cur.close(); conn.close()
        abort(404)
    is_admin = bool(session.get("admin"))
    if not is_admin and not (session.get("logged_in") and
                             session.get("portal_mobile") == owner[0]):
        cur.close(); conn.close()
        abort(403)
    path = os.path.join(UPLOAD_DIR, "ack", "%d.pdf" % app_id)
    if os.path.exists(path):
        cur.close(); conn.close()
        return send_file(path, mimetype="application/pdf")
    data = generate_acknowledgment(cur, app_id)
    cur.close(); conn.close()
    return send_file(io.BytesIO(data), mimetype="application/pdf")


def _reset_code_hash(code):
    key = app.config["SECRET_KEY"].encode("utf-8")
    return hmac.new(key, code.encode("utf-8"), hashlib.sha256).hexdigest()


def _clear_reset_session():
    for key in (
        "password_reset_id",
        "password_reset_mobile",
        "password_reset_verified_at",
    ):
        session.pop(key, None)


@app.route("/status/reset", methods=["GET", "POST"])
def reset_password():
    if request.method == "GET":
        return render_template("reset.html")

    mobile = request.form.get("mobile", "").strip()

    if not re.fullmatch(r"[0-9]{10}", mobile):
        flash("If an account matches that mobile number, a reset code can be sent.")
        return redirect(url_for("status_login"))

    conn = get_db()
    cur = conn.cursor()
    code = None
    reset_otp_id = None

    try:
        cur.execute(
            "SELECT mobile FROM portal_users WHERE mobile = %s",
            (mobile,),
        )
        account = cur.fetchone()

        if account:
            code = str(secrets.randbelow(900000) + 100000)

            cur.execute(
                """
                UPDATE password_reset_otps
                SET consumed_at = CURRENT_TIMESTAMP
                WHERE mobile = %s AND consumed_at IS NULL
                """,
                (mobile,),
            )

            cur.execute(
                """
                INSERT INTO password_reset_otps
                    (mobile, code_hash, expires_at)
                VALUES (
                    %s, %s,
                    CURRENT_TIMESTAMP + (%s * INTERVAL '1 second')
                )
                RETURNING id
                """,
                (mobile, _reset_code_hash(code), OTP_VALIDITY_SECONDS),
            )
            reset_otp_row = cur.fetchone()

            if not reset_otp_row:
                raise RuntimeError("Password reset OTP was not created")

            reset_otp_id = reset_otp_row[0]
            conn.commit()

    except Exception:
        conn.rollback()
        app.logger.exception("Password reset request failed")
        flash("Unable to process the request. Please try again.")
        return redirect(url_for("status_login"))

    finally:
        cur.close()
        conn.close()


    if code:
        sms_queued = send_sms(
            mobile,
            "Sewa Setu password reset code: %s. "
            "It expires in 5 minutes. Do not share this code." % code,
        )

        if not sms_queued and reset_otp_id is not None:
            cleanup_conn = None
            cleanup_cur = None

            try:
                cleanup_conn = get_db()
                cleanup_cur = cleanup_conn.cursor()
                cleanup_cur.execute(
                    """
                    UPDATE password_reset_otps
                    SET consumed_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    AND mobile = %s
                    AND consumed_at IS NULL
                    """,
                    (reset_otp_id, mobile),
                )
                cleanup_conn.commit()
            except Exception:
                if cleanup_conn is not None:
                    cleanup_conn.rollback()
                app.logger.exception(
                    "Failed to invalidate reset OTP after SMS queue failure"
                )
            finally:
                if cleanup_cur is not None:
                    cleanup_cur.close()
                if cleanup_conn is not None:
                    cleanup_conn.close()


    # The verification page receives the mobile number for both existing
    # and nonexistent accounts to avoid exposing account existence.
    flash("If an account matches that mobile number, a reset code can be sent.")
    return redirect(url_for("verify_reset_otp", mobile=mobile))


@app.route("/status/reset/verify", methods=["GET", "POST"])
def verify_reset_otp():
    mobile = request.values.get("mobile", "").strip()

    if not re.fullmatch(r"[0-9]{10}", mobile):
        return redirect(url_for("reset_password"))

    if request.method == "GET":
        return render_template("reset_verify.html", mobile=mobile)

    code = request.form.get("otp", "").strip()

    if not re.fullmatch(r"[0-9]{6}", code):
        flash("Invalid or expired reset code.")
        return render_template("reset_verify.html", mobile=mobile)

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, code_hash, expires_at, failed_attempts, consumed_at
            FROM password_reset_otps
            WHERE mobile = %s
            ORDER BY id DESC
            LIMIT 1
            FOR UPDATE
            """,
            (mobile,),
        )
        row = cur.fetchone()

        if not row or row[3] >= 5 or row[4] is not None:
            conn.rollback()
            flash("Invalid or expired reset code.")
            return render_template("reset_verify.html", mobile=mobile)

        cur.execute(
            "SELECT (%s > CURRENT_TIMESTAMP)",
            (row[2],),
        )
        not_expired = cur.fetchone()[0]

        if not not_expired:
            conn.rollback()
            flash("Invalid or expired reset code.")
            return render_template("reset_verify.html", mobile=mobile)

        if not hmac.compare_digest(row[1], _reset_code_hash(code)):
            cur.execute(
                """
                UPDATE password_reset_otps
                SET failed_attempts = failed_attempts + 1
                WHERE id = %s AND consumed_at IS NULL
                """,
                (row[0],),
            )
            conn.commit()
            flash("Invalid or expired reset code.")
            return render_template("reset_verify.html", mobile=mobile)

        conn.commit()
        session.clear()
        session.permanent = True
        session["password_reset_id"] = row[0]
        session["password_reset_mobile"] = mobile
        session["password_reset_verified_at"] = datetime.now().timestamp()

    except Exception:
        conn.rollback()
        app.logger.exception("Reset OTP verification failed")
        flash("Unable to verify the code. Please try again.")
        return render_template("reset_verify.html", mobile=mobile)

    finally:
        cur.close()
        conn.close()

    return redirect(url_for("set_reset_password"))


@app.route("/status/reset/password", methods=["GET", "POST"])
def set_reset_password():
    reset_id = session.get("password_reset_id")
    mobile = session.get("password_reset_mobile")
    verified_at = session.get("password_reset_verified_at")
    now = datetime.now().timestamp()

    if (
        not isinstance(reset_id, int)
        or not isinstance(mobile, str)
        or not isinstance(verified_at, (int, float))
        or now - verified_at > OTP_VALIDITY_SECONDS
        or now < verified_at
    ):
        _clear_reset_session()
        flash("Please request and verify a new reset code.")
        return redirect(url_for("reset_password"))

    if request.method == "GET":
        return render_template("reset_password.html")

    password = request.form.get("password", "")
    confirm = request.form.get("confirm_password", "")

    if not 12 <= len(password) <= 128:
        flash("Your new password must be between 12 and 128 characters.")
        return render_template("reset_password.html")

    if password != confirm:
        flash("The passwords do not match.")
        return render_template("reset_password.html")

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id
            FROM password_reset_otps
            WHERE id = %s
              AND mobile = %s
              AND consumed_at IS NULL
              AND expires_at > CURRENT_TIMESTAMP
              AND failed_attempts < 5
            FOR UPDATE
            """,
            (reset_id, mobile),
        )

        if not cur.fetchone():
            conn.rollback()
            _clear_reset_session()
            flash("The reset code has expired or has already been used.")
            return redirect(url_for("reset_password"))

        cur.execute(
            "UPDATE portal_users SET password_hash = %s WHERE mobile = %s",
            (hash_password(password), mobile),
        )

        if cur.rowcount != 1:
            conn.rollback()
            _clear_reset_session()
            flash("Unable to reset the password. Please request a new code.")
            return redirect(url_for("reset_password"))

        cur.execute(
            """
            UPDATE password_reset_otps
            SET consumed_at = CURRENT_TIMESTAMP
            WHERE id = %s AND consumed_at IS NULL
            """,
            (reset_id,),
        )

        if cur.rowcount != 1:
            conn.rollback()
            _clear_reset_session()
            flash("Unable to reset the password. Please request a new code.")
            return redirect(url_for("reset_password"))

        conn.commit()

    except Exception:
        conn.rollback()
        app.logger.exception("Password reset completion failed")
        flash("Unable to reset the password. Please try again.")
        return render_template("reset_password.html")

    finally:
        cur.close()
        conn.close()

    _clear_reset_session()
    flash("Your password has been reset. Please log in with your new password.")
    return redirect(url_for("status_login"))

# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if (ADMIN_USERNAME and ADMIN_PASSWORD and
                request.form.get("username") == ADMIN_USERNAME and
                request.form.get("password") == ADMIN_PASSWORD):
            session.clear()
            session["logged_in"] = True
            session["admin"] = True
            return redirect(url_for("admin_dashboard"))
        flash("Invalid credentials.")
    return render_template("admin_login.html")


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("admin_login"))


@app.route("/admin/dashboard")
def admin_dashboard():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT status, count(*) FROM applications GROUP BY status")
    by_status = cur.fetchall()
    cur.execute("SELECT count(*) FROM applications WHERE status = 'PENDING' "
                "AND submitted_at < %s", (datetime.now() - timedelta(days=SLA_DAYS),))
    overdue = cur.fetchone()[0]
    cur.execute("SELECT block, count(*) FROM applications WHERE status = 'PENDING' "
                "GROUP BY block ORDER BY count(*) DESC")
    by_block = cur.fetchall()
    cur.close(); conn.close()
    return render_template("admin_dashboard.html", by_status=by_status,
                           overdue=overdue, by_block=by_block, sla=SLA_DAYS)


@app.route("/admin/applications")
def admin_list():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    status = request.args.get("status", "PENDING")
    page = int(request.args.get("page", 1))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, application_no, applicant_name, mobile, block, status, "
                "submitted_at FROM applications WHERE status = %s "
                "ORDER BY submitted_at ASC LIMIT 50 OFFSET %s",
                (status, (page - 1) * 50))
    rows = cur.fetchall()
    cur.close(); conn.close()
    return render_template("admin_list.html", rows=rows, status=status, page=page)


@app.route("/admin/application/<int:app_id>")
def admin_view(app_id):
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT application_no, applicant_name, mobile, dob, gender, "
                "marital_status, village, block, bank_account, ifsc, doc_path, "
                "status, submitted_at, decided_at, decided_by "
                "FROM applications WHERE id = %s", (app_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        abort(404)
    return render_template("admin_view.html", a=row, app_id=app_id)


@app.route("/admin/approve/<int:app_id>", methods=["POST"])
def admin_approve(app_id):
    if not session.get("admin"):
        abort(403)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status = 'APPROVED', decided_at = %s "
                "WHERE id = %s", (datetime.now(), app_id))
    conn.commit()
    cur.close(); conn.close()
    flash("Application approved.")
    return redirect(url_for("admin_list"))


@app.route("/admin/reject/<int:app_id>", methods=["POST"])
def admin_reject(app_id):
    if not session.get("admin"):
        abort(403)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status = 'REJECTED', decided_at = %s "
                "WHERE id = %s", (datetime.now(), app_id))
    conn.commit()
    cur.close(); conn.close()
    flash("Application rejected.")
    return redirect(url_for("admin_list"))


# ---------------------------------------------------------------------------
# Unused / legacy
# ---------------------------------------------------------------------------

def export_to_excel(rows):
    # Was used for the monthly disbursement report before eKosh integration.
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["application_no", "name", "account", "ifsc", "amount"])
    for r in rows:
        writer.writerow(list(r) + ["250"])
    return out.getvalue()


def old_payment_gateway_callback(txn):
    # retained for reference; eChallan integration was descoped in Phase 2
    status = txn.get("STATUS")
    if status == "0300":
        return "SUCCESS"
    elif status == "0399":
        return "FAILED"
    return "PENDING"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
