import hashlib
import re
from pathlib import Path

from flask import Flask, Response, jsonify, request, render_template, redirect, url_for, flash, session
from config import get_config
from auth import (
    get_current_user,
    login_user,
    logout_user,
    login_required,
    role_required,
    find_user,
    authenticate_user,
    register_user,
    init_user_store,
    get_user_store,
    DEMO_USERS,
)
from cqrs import (
    EventStore,
    BiomarkerReadModel,
    CommandHandler,
    QueryHandler,
    RecordBiomarkerCommand,
    EvaluateBiomarkerCommand,
    ReviewBiomarkerCommand,
    ImportLabReportCommand,
    GetBiomarkerByIdQuery,
    ListBiomarkersQuery,
    GetDashboardStatsQuery,
    GetBiomarkerHistoryQuery,
    interpret_free_text_window,
)
from cqrs.queries import interpret_free_text_window
from rag import ClinicalVectorStore
from mcp_service import MCPServer
from mcp_service.tools import patient_history_comparison
from agent import AIBackgroundWorker
from lab_import import SAMPLE_LINES, build_text_pdf, inspect_pdf
from biomarker_choices import BIOMARKER_CHOICES, OTHER_BIOMARKER, choice_names, lab_label, matching_names, range_for

PDF_ERROR_MESSAGES = {
    "missing": "A PDF file is required",
    "too_large": "File exceeds 5MB",
    "not_pdf": "The file must be a PDF",
    "unreadable": "The PDF could not be read",
    "no_text": "The PDF has no text layer",
    "no_rows": "No lab row with a name, value, and unit was found",
}
PDF_ERROR_FLASH = {
    "missing": "נא לבחור קובץ PDF.",
    "too_large": "גודל הקובץ מוגבל ל-5MB.",
    "not_pdf": "הקובץ חייב להיות PDF.",
    "unreadable": "לא ניתן לקרוא את קובץ ה-PDF.",
    "no_text": "לקובץ אין שכבת טקסט. PDF סרוק לא נתמך.",
    "no_rows": "לא נמצאה שורת בדיקה עם שם, ערך ויחידה.",
}


def clean_upload_name(name: str) -> str:
    base = Path(name or "lab-report.pdf").name
    base = re.sub(r"[^\w.\- \u0590-\u05FF]", "_", base).strip("._ ")
    return (base or "lab-report.pdf")[:180]


def _chart_number(value: float) -> str:
    """Short number for chart labels, without trailing zeros."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _normal_bounds(biomarker: dict):
    """The range drawn on the chart: the saved evaluation range, otherwise the listed adult range."""
    saved = biomarker.get("reference_range") or {}
    try:
        low = float(saved.get("min"))
        high = float(saved.get("max"))
    except (TypeError, ValueError):
        low = high = None
    if low is None or high is None or low > high:
        spec = range_for(biomarker.get("biomarker_name"))
        if not spec:
            return None, None
        low, high = spec["normal_min"], spec["normal_max"]
    return low, high


def comparison_chart(trend: dict, normal_min=None, normal_max=None) -> dict | None:
    """Line chart of earlier results plus the current one. None when there is no earlier result."""
    if not trend or trend.get("direction") == "אין היסטוריה":
        return None
    points = []
    for row in trend.get("previous") or []:
        points.append({
            "value": float(row["value"]),
            "measured_at": str(row.get("measured_at") or ""),
            "current": False,
        })
    points.append({
        "value": float(trend["current_value"]),
        "measured_at": str(trend.get("measured_at") or ""),
        "current": True,
    })
    points.sort(key=lambda point: point["measured_at"])
    values = [point["value"] for point in points]
    has_range = normal_min is not None and normal_max is not None and normal_min <= normal_max
    scale_values = list(values)
    if has_range:
        scale_values.extend([float(normal_min), float(normal_max)])
    low = min(scale_values)
    high = max(scale_values)
    if high == low:
        low -= 1
        high += 1
    padding = (high - low) * 0.2
    low -= padding
    high += padding
    width, height = 560, 210
    left, right, top, bottom = 8, 8, 22, 36
    plot_width = width - left - right
    plot_height = height - top - bottom

    def y_of(value: float) -> float:
        return top + plot_height * (1 - (value - low) / (high - low))

    band = None
    if has_range:
        band_top = y_of(float(normal_max))
        band_bottom = y_of(float(normal_min))
        band = {
            "x": left,
            "y": round(min(band_top, band_bottom), 1),
            "width": plot_width,
            "height": round(abs(band_bottom - band_top), 1),
            "min_label": _chart_number(float(normal_min)),
            "max_label": _chart_number(float(normal_max)),
        }
    count = len(points)
    for index, point in enumerate(points):
        point["x"] = round(left + (plot_width / 2 if count == 1 else plot_width * index / (count - 1)), 1)
        point["y"] = round(y_of(point["value"]), 1)
        point["value_label"] = _chart_number(point["value"])
        stamp = point["measured_at"][:10]
        point["label"] = f"{stamp[8:10]}.{stamp[5:7]}" if len(stamp) >= 10 else ""
        if not has_range:
            point["zone"] = "unknown"
        elif point["value"] > float(normal_max):
            point["zone"] = "above"
        elif point["value"] < float(normal_min):
            point["zone"] = "below"
        else:
            point["zone"] = "inside"
    return {
        "width": width,
        "height": height,
        "axis_top": top,
        "axis_bottom": top + plot_height,
        "points": points,
        "band": band,
        "polyline": " ".join(f"{point['x']},{point['y']}" for point in points),
    }


def create_app(config_name=None):
    app = Flask(__name__)
    config_obj = get_config(config_name)
    app.config.from_object(config_obj)

    # Initialize Event Sourcing & CQRS architecture
    db_uri = app.config.get("SQLALCHEMY_DATABASE_URI")
    init_user_store(db_uri)
    event_store = EventStore(db_uri)
    read_model = BiomarkerReadModel()

    # Hydrate / Rebuild read model on startup from existing events
    all_events = event_store.get_all_events()
    read_model.rebuild_from_events(all_events)

    commands = CommandHandler(event_store, read_model)
    queries = QueryHandler(read_model, event_store)

    # Initialize RAG, MCP, and AI Worker
    vector_store_uri = app.config.get("VECTOR_DB_URI", "vector_store")
    vector_store = ClinicalVectorStore(persist_directory=vector_store_uri)
    mcp_server = MCPServer()
    ai_worker = AIBackgroundWorker(
        config_name=config_name,
        event_store=event_store,
        vector_store=vector_store,
    )
    app.extensions["ai_worker"] = ai_worker

    def refresh_projections():
        """Reload the in-memory read model when the other process appended events."""
        token = event_store.sync_token()
        if token == read_model.sync_token:
            return
        read_model.rebuild_from_events(event_store.get_all_events())
        read_model.sync_token = token
        vector_store.reindex_patient_biomarkers(read_model.list_all())

    read_model.sync_token = None
    refresh_projections()

    def collect_biomarkers(patient_id, name, risk_level, measured_from, measured_to, free_text):
        refresh_projections()
        phrase_from, phrase_to = interpret_free_text_window(free_text or "")
        if phrase_from and not measured_from:
            measured_from = phrase_from
        if phrase_to and not measured_to:
            measured_to = phrase_to
        biomarker_ids = None
        if free_text:
            hits = vector_store.search_patient_biomarkers(free_text, patient_id=patient_id)
            biomarker_ids = [hit["id"] for hit in hits]
        return queries.handle(ListBiomarkersQuery(
            patient_id=patient_id,
            biomarker_name=name or None,
            risk_level=risk_level or None,
            measured_from=measured_from or None,
            measured_to=measured_to or None,
            biomarker_ids=biomarker_ids,
        ))
    @app.context_processor
    def inject_lab_label():
        return {"lab_label": lab_label}

    app.extensions["ai_worker"] = ai_worker
    read_model.sync_token = event_store.sync_token()
    vector_store.reindex_patient_biomarkers(read_model.list_all())

    def refresh_projections():
        token = event_store.sync_token()
        if token == read_model.sync_token:
            return
        read_model.rebuild_from_events(event_store.get_all_events())
        read_model.sync_token = token
        vector_store.reindex_patient_biomarkers(read_model.list_all())

    def collect_biomarkers(patient_id, name, risk_level, measured_from, measured_to, free_text):
        refresh_projections()
        phrase_from, phrase_to = interpret_free_text_window(free_text)
        if phrase_from and not measured_from:
            measured_from = phrase_from
        if phrase_to and not measured_to:
            measured_to = phrase_to
        matched_names = matching_names(free_text) if free_text else []
        biomarker_ids = None
        if free_text and not matched_names:
            hits = vector_store.search_patient_biomarkers(free_text, patient_id=patient_id)
            biomarker_ids = [hit["id"] for hit in hits]
        rows = queries.handle(ListBiomarkersQuery(
            patient_id=patient_id or None,
            biomarker_name=name or None,
            risk_level=risk_level or None,
            measured_from=measured_from or None,
            measured_to=measured_to or None,
            biomarker_ids=biomarker_ids,
        ))
        if matched_names:
            allowed = {item.lower() for item in matched_names}
            rows = [row for row in rows if str(row.get("biomarker_name") or "").lower() in allowed]
        return rows

    def list_patients():
        """Registered patients plus anyone who already has lab results."""
        refresh_projections()
        directory = {}
        for user in get_user_store().list_users():
            if str(user.get("role") or "").upper() != "PATIENT":
                continue
            directory[user["id"]] = user.get("name") or user["id"]
        grouped = {}
        for row in read_model.list_all():
            pid = str(row.get("patient_id") or "").strip() or "anonymous"
            grouped.setdefault(pid, []).append(row)
            directory.setdefault(pid, pid)
        patients = []
        for pid, name in directory.items():
            rows = grouped.get(pid, [])
            patients.append({
                "id": pid,
                "name": name,
                "test_count": len(rows),
                "alert_count": sum(
                    1 for row in rows if row.get("risk_level") in ("ELEVATED", "CRITICAL")
                ),
            })
        patients.sort(key=lambda item: item["name"])
        return patients

    def patient_display_name(patient_id):
        known = find_user(patient_id)
        if known and known.get("role") == "PATIENT" and known.get("name"):
            return known["name"]
        return patient_id

    @app.get("/health")
    def health():
        is_mssql = event_store.engine.dialect.name == "mssql"
        db_provider = "Somee.com Cloud MSSQL (tvonaMiri.mssql.somee.com)" if is_mssql else "In-Memory Test DB"
        return jsonify({
            "status": "ok",
            "service": "MedMetrics",
            "database_provider": db_provider,
            "database_dialect": event_store.engine.dialect.name,
            "event_sourcing": "active",
            "total_events_in_store": len(event_store.get_all_events()),
            "rag_documents_indexed": vector_store.count(),
            "mcp_tools_available": len(mcp_server.list_tools()["tools"]),
        })

    # 1. Record Biomarker (Command)
    @app.post("/biomarkers")
    def record_biomarker():
        payload = request.get_json(silent=True) or {}
        name = payload.get("name") or payload.get("biomarker_name")
        value = payload.get("value")
        unit = payload.get("unit")
        patient_id = payload.get("patient_id", "patient-001")
        notes = payload.get("notes", "")
        measured_at = payload.get("measured_at")

        if not name or value is None or not unit:
            return jsonify({"error": "name, value, and unit are required"}), 400

        cmd = RecordBiomarkerCommand(
            biomarker_name=name,
            value=value,
            unit=unit,
            patient_id=patient_id,
            measured_at=measured_at,
            notes=notes,
        )
        entry = commands.handle(cmd)
        return jsonify(entry), 201

    # 2. List Biomarkers (Query - with filtering)
    @app.get("/biomarkers")
    def list_biomarkers():
        return jsonify(collect_biomarkers(
            request.args.get("patient_id"),
            request.args.get("name", "").strip(),
            request.args.get("risk_level", "").strip(),
            request.args.get("measured_from", "").strip(),
            request.args.get("measured_to", "").strip(),
            request.args.get("q", "").strip(),
        ))

    # 3. Get Biomarker details (Query)
    @app.get("/biomarkers/<biomarker_id>")
    def get_biomarker(biomarker_id):
        refresh_projections()
        item = queries.handle(GetBiomarkerByIdQuery(biomarker_id))
        if not item:
            return jsonify({"error": "Biomarker not found"}), 404
        return jsonify(item)

    # 4. Get Event Stream / History (Event Sourcing Audit Trail Query)
    @app.get("/biomarkers/<biomarker_id>/history")
    def get_biomarker_history(biomarker_id):
        history = queries.handle(GetBiomarkerHistoryQuery(biomarker_id))
        return jsonify({
            "biomarker_id": biomarker_id,
            "events_count": len(history),
            "event_stream": history,
        })

    # 5. Evaluate Biomarker (Command - triggered by AI Agent)
    @app.post("/biomarkers/<biomarker_id>/evaluate")
    def evaluate_biomarker(biomarker_id):
        payload = request.get_json(silent=True) or {}
        risk_level = payload.get("risk_level", "NORMAL")
        status = payload.get("status", "EVALUATED")
        clinical_summary = payload.get("clinical_summary", "Evaluation complete.")
        reference_range = payload.get("reference_range", {})
        rag_citations = payload.get("rag_citations", [])
        web_findings = payload.get("web_findings", "")
        confidence_score = payload.get("confidence_score", 1.0)

        try:
            cmd = EvaluateBiomarkerCommand(
                biomarker_id=biomarker_id,
                risk_level=risk_level,
                status=status,
                reference_range=reference_range,
                clinical_summary=clinical_summary,
                rag_citations=rag_citations,
                web_findings=web_findings,
                confidence_score=confidence_score,
            )
            updated = commands.handle(cmd)
            return jsonify(updated), 200
        except ValueError as e:
            return jsonify({"error": str(e)}), 404

    # 6. Clinician Review (Command - triggered by Doctor)
    @app.post("/biomarkers/<biomarker_id>/review")
    def review_biomarker(biomarker_id):
        payload = request.get_json(silent=True) or {}
        clinician_id = payload.get("clinician_id", "doc-101")
        decision = payload.get("decision", "APPROVED")
        clinician_notes = payload.get("clinician_notes") or payload.get("notes", "")

        try:
            cmd = ReviewBiomarkerCommand(
                biomarker_id=biomarker_id,
                clinician_id=clinician_id,
                decision=decision,
                clinician_notes=clinician_notes,
            )
            updated = commands.handle(cmd)
            return jsonify(updated), 200
        except ValueError as e:
            return jsonify({"error": str(e)}), 404

    # 7. Dashboard Stats (Query)
    @app.get("/dashboard/stats")
    def dashboard_stats():
        return jsonify(queries.handle(GetDashboardStatsQuery()))

    # 8. Admin Event Rebuild (Event Replay demonstration)
    @app.post("/admin/rebuild-projections")
    def rebuild_projections():
        read_model.sync_token = None
        refresh_projections()
        events = event_store.get_all_events()
        return jsonify({
            "message": "Projections rebuilt successfully from Event Store",
            "events_replayed": len(events),
            "total_biomarkers": len(read_model.list_all()),
        })

    # 9. Trigger Autonomous AI Agent on Pending Biomarkers
    @app.post("/agent/process-pending")
    def process_pending_ai():
        refresh_projections()
        pending = ai_worker.find_pending_biomarkers()
        return jsonify({
            "status": "accepted",
            "message": "Background worker will evaluate pending biomarkers",
            "evaluations_processed": 0,
            "remaining_pending": len(pending),
        }), 202

    # 10. AI Agent & RAG Status
    @app.get("/agent/status")
    def agent_status():
        pending = ai_worker.find_pending_biomarkers()
        return jsonify({
            "agent_type": "LangGraph Clinical Evaluation Deep Agent",
            "framework": "LangGraph + ChromaDB + FastMCP",
            "pending_evaluations_count": len(pending),
            "pending_biomarkers": [p.get("biomarker_id") for p in pending],
            "rag_collection_count": vector_store.count(),
        })

    # 11. Direct Vector RAG Search
    @app.get("/rag/search")
    def search_rag():
        query_text = request.args.get("query", "")
        biomarker = request.args.get("biomarker")
        if not query_text:
            return jsonify({"error": "query parameter is required"}), 400
        results = vector_store.search_guidelines(query_text, biomarker=biomarker)
        return jsonify({"query": query_text, "results": results})

    # 12. MCP Standard JSON-RPC Endpoint
    @app.post("/mcp/jsonrpc")
    def mcp_jsonrpc():
        req_json = request.get_json(silent=True) or {}
        res = mcp_server.handle_request(req_json)
        return jsonify(res)

    # =========================================================================
    # Web UI Routes (HTML Templates, Session Auth, 5 User Flows)
    # =========================================================================

    @app.context_processor
    def inject_globals():
        return {
            "current_user": get_current_user(),
            "demo_users": DEMO_USERS,
        }

    def format_dt(value):
        if not value:
            return ""
        if hasattr(value, "strftime"):
            return value.strftime("%Y-%m-%d %H:%M")
        return str(value)[:16].replace("T", " ")

    app.jinja_env.filters["format_dt"] = format_dt

    @app.get("/")
    def index():
        if get_current_user():
            return redirect(url_for("dashboard_view"))
        return redirect(url_for("login_view"))

    @app.get("/login")
    def login_view():
        if get_current_user():
            return redirect(url_for("dashboard_view"))
        return render_template("login.html")

    @app.post("/login")
    def login_action():
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if not username:
            flash("נא להזין שם משתמש.", "warning")
            return redirect(url_for("login_view"))

        user = None
        if password:
            user = authenticate_user(username, password)
            if not user:
                flash("שם משתמש או סיסמה שגויים. אנא נסה שוב או השתמש בכניסה המהירה.", "danger")
                return redirect(url_for("login_view"))
        else:
            # Fallback for convenience if password omitted: check demo users or registered users
            user = find_user(username)
            if not user:
                flash("משתמש לא נמצא. אנא הירשם למערכת או הזן סיסמה.", "danger")
                return redirect(url_for("login_view"))

        login_user(user)
        flash(f"שלום {user['name']}! התחברת בהצלחה.", "success")
        next_url = request.args.get("next") or url_for("dashboard_view")
        return redirect(next_url)

    @app.get("/register")
    def register_view():
        if get_current_user():
            return redirect(url_for("dashboard_view"))
        return render_template("register.html")

    @app.post("/register")
    def register_action():
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        confirm_password = request.form.get("confirm_password", "").strip()
        role = request.form.get("role", "PATIENT").strip().upper()

        if password != confirm_password:
            flash("אימות הסיסמה אינו תואם לסיסמה שהוזנה.", "danger")
            return render_template("register.html", name=name, username=username, role=role)

        success, msg, user = register_user(
            name=name,
            username=username,
            password=password,
            role=role,
        )

        if not success:
            flash(msg, "danger")
            return render_template("register.html", name=name, username=username, role=role)

        login_user(user)
        flash(f"ברוך הבא {user['name']}! נרשמת בהצלחה למערכת בתפקיד {user['role_display']}.", "success")
        return redirect(url_for("dashboard_view"))

    @app.get("/login/quick/<user_id>")
    def quick_login_action(user_id):
        user = find_user(user_id) or DEMO_USERS.get(user_id)
        if user:
            login_user(user)
            flash(f"התחברת כ-{user['name']} ({user['role_display']}).", "success")
        return redirect(url_for("dashboard_view"))

    @app.get("/logout")
    def logout_action():
        logout_user()
        flash("התנתקת מהמערכת בהצלחה.", "info")
        return redirect(url_for("login_view"))

    # User Flow 5: Analytics Dashboard
    @app.get("/dashboard")
    @login_required
    def dashboard_view():
        refresh_projections()
        user = get_current_user()
        is_clinician = bool(user and user.get("role") == "CLINICIAN")
        patient_id = user["id"] if user and user.get("role") == "PATIENT" else None
        stats = queries.handle(GetDashboardStatsQuery(patient_id=patient_id))
        recent = [] if is_clinician else queries.handle(ListBiomarkersQuery(patient_id=patient_id))[:6]
        all_events = event_store.get_all_events()
        pending = ai_worker.find_pending_biomarkers()
        if patient_id:
            pending = [p for p in pending if p.get("patient_id") == patient_id]
        return render_template(
            "dashboard.html",
            stats=stats,
            recent_biomarkers=recent,
            patients=list_patients() if is_clinician else [],
            total_events=len(all_events),
            pending_count=len(pending),
            rag_count=vector_store.count(),
        )

    @app.post("/dashboard/run-ai-worker")
    @login_required
    def run_ai_worker_action():
        refresh_projections()
        remaining = len(ai_worker.find_pending_biomarkers())
        if remaining:
            flash("הרשומות יתעדכנו בעוד רגע.", "success")
        else:
            flash("אין בדיקות ממתינות.", "info")
        return redirect(url_for("dashboard_view"))

    @app.post("/dashboard/rebuild-projections")
    @login_required
    def rebuild_projections_action():
        read_model.sync_token = None
        refresh_projections()
        flash("הנתונים רועננו.", "success")
        return redirect(url_for("dashboard_view"))

    # User Flows 2 & 3: Biomarkers Table & Search
    @app.get("/biomarkers-view")
    @login_required
    def biomarkers_view():
        name = request.args.get("name", "").strip()
        label_hits = matching_names(name) if name else []
        if len(label_hits) == 1:
            name = label_hits[0]
        risk_level = request.args.get("risk_level", "").strip()
        measured_from = request.args.get("measured_from", "").strip()
        measured_to = request.args.get("measured_to", "").strip()
        free_text = request.args.get("q", "").strip()

        user = get_current_user()
        requested_patient = (request.args.get("patient_id") or "").strip()
        if user and user.get("role") == "CLINICIAN" and not requested_patient:
            return render_template("patients.html", patients=list_patients())

        patient_id = None
        if user and user.get("role") == "PATIENT":
            patient_id = user.get("id")
        elif user and user.get("role") == "CLINICIAN":
            patient_id = requested_patient

        items = collect_biomarkers(
            patient_id=patient_id,
            name=name,
            risk_level=risk_level,
            measured_from=measured_from,
            measured_to=measured_to,
            free_text=free_text,
        )
        return render_template(
            "biomarkers.html",
            biomarkers=items,
            filter_name=name,
            filter_risk=risk_level,
            filter_from=measured_from,
            filter_to=measured_to,
            filter_query=free_text,
            biomarker_choices=BIOMARKER_CHOICES,
            selected_patient_id=patient_id if user and user.get("role") == "CLINICIAN" else None,
            selected_patient_name=patient_display_name(patient_id) if user and user.get("role") == "CLINICIAN" else "",
        )

    # User Flow 1: Data Entry
    @app.get("/biomarkers-view/new")
    @login_required
    def new_biomarker_view():
        preset_patient = (request.args.get("patient_id") or "").strip()
        return render_template(
            "entry.html",
            biomarker_choices=BIOMARKER_CHOICES,
            preset_patient=preset_patient,
        )

    @app.post("/biomarkers-view/new")
    @login_required
    def create_biomarker_action():
        name = (request.form.get("name") or "").strip()
        if name == OTHER_BIOMARKER:
            name = (request.form.get("other_name") or "").strip()
            if not name:
                flash("נא להזין שם מדד.", "danger")
                return redirect(url_for("new_biomarker_view"))
        elif name not in choice_names():
            flash("נא לבחור מדד מהרשימה.", "danger")
            return redirect(url_for("new_biomarker_view"))
        if len(name) > 80:
            flash("שם המדד ארוך מדי.", "danger")
            return redirect(url_for("new_biomarker_view"))

        value_raw = request.form.get("value", 0)
        try:
            value = float(value_raw)
        except (ValueError, TypeError):
            flash("נא להזין ערך מספרי תקין.", "danger")
            return redirect(url_for("new_biomarker_view"))

        unit = (request.form.get("unit") or "").strip()
        if not unit:
            flash("נא להזין יחידת מידה.", "danger")
            return redirect(url_for("new_biomarker_view"))
        user = get_current_user()
        if user and user.get("role") == "PATIENT":
            patient_id = user["id"]
        else:
            patient_id = (request.form.get("patient_id") or "").strip() or "patient-001"
        notes = request.form.get("notes", "")

        cmd = RecordBiomarkerCommand(
            biomarker_name=name,
            value=value,
            unit=unit,
            patient_id=patient_id,
            notes=notes,
        )
        entry = commands.handle(cmd)
        read_model.sync_token = None

        flash("המדד נרשם.", "success")
        return redirect(url_for("biomarker_detail_view", biomarker_id=entry["biomarker_id"]))

    # User Flow 4: Detailed View
    @app.get("/biomarkers-view/<biomarker_id>")
    @login_required
    def biomarker_detail_view(biomarker_id):
        refresh_projections()
        item = queries.handle(GetBiomarkerByIdQuery(biomarker_id))
        user = get_current_user()
        if item and user and user.get("role") == "PATIENT" and item.get("patient_id") != user["id"]:
            item = None
        if not item:
            flash("מדד לא נמצא במערכת.", "danger")
            return redirect(url_for("biomarkers_view"))

        history = queries.handle(GetBiomarkerHistoryQuery(biomarker_id))
        prior_rows = read_model.list_all(
            patient_id=item.get("patient_id"),
            biomarker_name=item.get("biomarker_name"),
        )
        trend = patient_history_comparison(
            patient_id=item.get("patient_id") or "",
            biomarker_name=item.get("biomarker_name") or "",
            value=item.get("value"),
            unit=item.get("unit") or "",
            measured_at=item.get("measured_at") or "",
            biomarker_id=biomarker_id,
            prior_measurements=prior_rows,
        )
        normal_min, normal_max = _normal_bounds(item)
        return render_template(
            "detail.html",
            biomarker=item,
            event_stream=history,
            trend=trend,
            chart=comparison_chart(trend, normal_min, normal_max),
            rag_citations=item.get("rag_citations", []),
            web_findings=item.get("web_findings", ""),
        )

    # Clinician Review Action (Human-in-the-Loop)
    @app.post("/biomarkers-view/<biomarker_id>/review")
    @login_required
    @role_required("CLINICIAN")
    def review_biomarker_action(biomarker_id):
        decision = request.form.get("decision", "APPROVED")
        notes = request.form.get("clinician_notes", "")
        user = get_current_user()

        cmd = ReviewBiomarkerCommand(
            biomarker_id=biomarker_id,
            clinician_id=user["id"],
            decision=decision,
            clinician_notes=notes,
        )
        commands.handle(cmd)
        flash("הסקירה נשמרה.", "success")
        return redirect(url_for("biomarker_detail_view", biomarker_id=biomarker_id))

    def resolve_import_patient(requested):
        user = get_current_user()
        if user and user.get("role") == "PATIENT":
            if requested and requested != user["id"]:
                return None
            return user["id"]
        return requested or "patient-001"

    @app.get("/biomarkers-view/import/sample.pdf")
    @login_required
    def download_sample_lab_pdf():
        payload = build_text_pdf(SAMPLE_LINES)
        return Response(
            payload,
            mimetype="application/pdf",
            headers={"Content-Disposition": "attachment; filename=medmetrics-lab-sample.pdf"},
        )

    @app.get("/biomarkers-view/import")
    @login_required
    def import_lab_view():
        user = get_current_user()
        default_patient = user["id"] if user and user.get("role") == "PATIENT" else "patient-001"
        return render_template("import_lab.html", default_patient=default_patient)

    @app.post("/biomarkers-view/import")
    @login_required
    def import_lab_parse_action():
        upload = request.files.get("file")
        if not upload or not upload.filename:
            flash(PDF_ERROR_FLASH["missing"], "danger")
            return redirect(url_for("import_lab_view"))
        data = upload.read()
        outcome = inspect_pdf(data)
        if outcome.get("error"):
            flash(PDF_ERROR_FLASH.get(outcome["error"], PDF_ERROR_FLASH["unreadable"]), "danger")
            return redirect(url_for("import_lab_view"))
        session["lab_import_preview"] = {
            "filename": clean_upload_name(upload.filename),
            "sha256": hashlib.sha256(data).hexdigest(),
            "rows": outcome["rows"],
            "unrecognized": outcome["unrecognized"],
        }
        return redirect(url_for("import_preview_view"))

    @app.get("/biomarkers-view/import/preview")
    @login_required
    def import_preview_view():
        preview = session.get("lab_import_preview")
        if not preview:
            flash("אין דוח ממתין לאישור. העלה PDF מחדש.", "warning")
            return redirect(url_for("import_lab_view"))
        user = get_current_user()
        default_patient = user["id"] if user and user.get("role") == "PATIENT" else "patient-001"
        return render_template(
            "import_preview.html",
            preview=preview,
            default_patient=default_patient,
            is_patient=bool(user and user.get("role") == "PATIENT"),
        )

    @app.post("/biomarkers-view/import/confirm")
    @login_required
    def import_confirm_action():
        preview = session.get("lab_import_preview")
        if not preview:
            flash("אין דוח ממתין לאישור. העלה PDF מחדש.", "warning")
            return redirect(url_for("import_lab_view"))

        selected = request.form.getlist("include")
        if not selected:
            flash("סמן לפחות שורה אחת לרישום.", "warning")
            return redirect(url_for("import_preview_view"))

        stored_rows = preview["rows"]
        accepted = []
        for raw_index in selected:
            try:
                index = int(raw_index)
                source = stored_rows[index]
                value = float(request.form.get(f"value_{index}"))
            except (TypeError, ValueError, IndexError):
                flash("הטופס לא תואם לחילוץ. העלה את הדוח מחדש.", "danger")
                return redirect(url_for("import_lab_view"))
            name = request.form.get(f"name_{index}", "")
            unit = request.form.get(f"unit_{index}", "")
            if (
                name != source["biomarker_name"]
                or unit != source["unit"]
                or abs(value - float(source["value"])) > 0.001
            ):
                flash("הטופס לא תואם לחילוץ. העלה את הדוח מחדש.", "danger")
                return redirect(url_for("import_lab_view"))
            accepted.append({"biomarker_name": name, "value": value, "unit": unit})

        patient_id = resolve_import_patient(request.form.get("patient_id"))
        if not patient_id:
            flash("מטופל יכול לייבא דוח רק עבור עצמו.", "danger")
            return redirect(url_for("import_preview_view"))

        try:
            result = commands.handle(ImportLabReportCommand(
                patient_id=patient_id,
                filename=preview["filename"],
                sha256=preview["sha256"],
                rows=accepted,
            ))
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("import_preview_view"))

        session.pop("lab_import_preview", None)
        flash(
            f"נרשמו {len(result['biomarker_ids'])} מדדים מדוח {preview['filename']}.",
            "success",
        )
        return redirect(url_for("biomarkers_view", patient_id=patient_id))

    @app.post("/api/lab-reports/parse")
    @login_required
    def api_parse_lab_report():
        upload = request.files.get("file")
        if not upload:
            return jsonify({"error": PDF_ERROR_MESSAGES["missing"]}), 400
        data = upload.read()
        outcome = inspect_pdf(data)
        if outcome.get("error"):
            return jsonify({"error": PDF_ERROR_MESSAGES.get(outcome["error"], PDF_ERROR_MESSAGES["unreadable"])}), 400
        return jsonify({
            "status": "ok",
            "filename": clean_upload_name(upload.filename or "lab-report.pdf"),
            "sha256": hashlib.sha256(data).hexdigest(),
            "rows": outcome["rows"],
            "unrecognized": outcome["unrecognized"],
        })

    @app.post("/api/lab-reports/import")
    @login_required
    def api_import_lab_report():
        payload = request.get_json(silent=True) or {}
        patient_id = resolve_import_patient(payload.get("patient_id"))
        if not patient_id:
            return jsonify({"error": "A patient can only import lab reports for themselves"}), 400
        try:
            result = commands.handle(ImportLabReportCommand(
                patient_id=patient_id,
                filename=clean_upload_name(payload.get("filename") or "lab-report.pdf"),
                sha256=str(payload.get("sha256") or ""),
                rows=payload.get("rows") or [],
            ))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"status": "ok", **result}), 201

    return app


app = create_app() if __name__ != "__mp_main__" else None


if __name__ == "__main__":
    import os
    from multiprocessing import Process
    from agent.worker import run_worker_process

    # The Flask reloader parent must not start a second worker. The child
    # process is the one that serves HTTP, and it sets WERKZEUG_RUN_MAIN.
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        Process(
            target=run_worker_process,
            daemon=True,
            name="medmetrics-ai-worker",
        ).start()
    app.run(debug=True)
