"""
Authentication and Authorization module for MedMetrics.
Provides persistent user management in database (MSSQL / SQLite),
secure password hashing (PBKDF2/SHA256 via Werkzeug), session authentication,
role-based access control (RBAC), and pre-configured demo personas (Patient & Clinician).
"""

import uuid
from functools import wraps
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List, Tuple

import sqlalchemy as sa
from sqlalchemy import text
from werkzeug.security import generate_password_hash, check_password_hash
from flask import session, redirect, url_for, flash, request

# Demo User Personas for 1-click evaluation
DEMO_USERS: Dict[str, Dict[str, Any]] = {
    "patient-001": {
        "id": "patient-001",
        "username": "dana",
        "name": "דנה לוי",
        "role": "PATIENT",
        "role_display": "מטופלת",
        "avatar": "👩",
        "description": "מטופלת - מעקב אחר מדדי גלוקוז ולחץ דם",
        "default_password": "dana",
    },
    "doc-101": {
        "id": "doc-101",
        "username": "dr_cohen",
        "name": "ד\"ר יוסי כהן",
        "role": "CLINICIAN",
        "role_display": "רופא מומחה / קלינאי",
        "avatar": "👨‍⚕️",
        "description": "רופא מומחה - סקירה ואישור חריגות והמלצות AI",
        "default_password": "doc",
    },
}


class UserStore:
    """Manages persistent user records in MSSQL (Somee) or SQLite."""

    def __init__(self, db_path_or_uri: Optional[str] = None):
        if not db_path_or_uri:
            from config import get_config
            db_path_or_uri = get_config().SQLALCHEMY_DATABASE_URI

        uri = str(db_path_or_uri)
        if uri == ":memory:" or uri == "sqlite:///:memory:":
            uri = "sqlite:///:memory:"
            self.engine = sa.create_engine(
                uri,
                connect_args={"check_same_thread": False},
                poolclass=sa.pool.StaticPool,
            )
        elif "sqlite" in uri and ":memory:" in uri:
            self.engine = sa.create_engine(
                uri,
                connect_args={"check_same_thread": False},
                poolclass=sa.pool.StaticPool,
            )
        elif uri.startswith("sqlite"):
            self.engine = sa.create_engine(uri, connect_args={"check_same_thread": False})
        else:
            self.engine = sa.create_engine(
                uri,
                pool_pre_ping=True,
                pool_recycle=1800,
            )

        self._init_db()

    def _init_db(self):
        import time
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                with self.engine.begin() as conn:
                    if self.engine.dialect.name == "sqlite":
                        conn.execute(text("""
                            CREATE TABLE IF NOT EXISTS users (
                                id TEXT PRIMARY KEY,
                                username TEXT UNIQUE NOT NULL,
                                password_hash TEXT NOT NULL,
                                name TEXT NOT NULL,
                                role TEXT NOT NULL,
                                role_display TEXT NOT NULL,
                                avatar TEXT NOT NULL,
                                created_at TEXT NOT NULL
                            )
                        """))
                        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username)"))
                    elif self.engine.dialect.name == "mssql":
                        conn.execute(text("""
                            IF OBJECT_ID('dbo.users', 'U') IS NULL
                            BEGIN
                                CREATE TABLE dbo.users (
                                    id VARCHAR(64) PRIMARY KEY,
                                    username VARCHAR(64) UNIQUE NOT NULL,
                                    password_hash VARCHAR(256) NOT NULL,
                                    name NVARCHAR(128) NOT NULL,
                                    role VARCHAR(32) NOT NULL,
                                    role_display NVARCHAR(64) NOT NULL,
                                    avatar NVARCHAR(16) NOT NULL,
                                    created_at DATETIME2 DEFAULT GETUTCDATE()
                                );
                                CREATE UNIQUE NONCLUSTERED INDEX idx_users_username ON dbo.users(username);
                            END
                        """))
                break
            except Exception:
                if attempt == max_attempts:
                    raise
                time.sleep(1.5 * attempt)

    def seed_demo_users(self) -> None:
        """Seeds default demo personas into database if they do not exist."""
        for demo_id, demo in DEMO_USERS.items():
            existing = self.get_by_id(demo_id) or self.get_by_username(demo["username"])
            if not existing:
                self.create_user(
                    username=demo["username"],
                    password=demo.get("default_password", "demo123"),
                    name=demo["name"],
                    role=demo["role"],
                    role_display=demo.get("role_display"),
                    avatar=demo.get("avatar"),
                    user_id=demo_id,
                )

    def create_user(
        self,
        username: str,
        password: str,
        name: str,
        role: str = "PATIENT",
        role_display: Optional[str] = None,
        avatar: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Creates and stores a new user record with hashed password."""
        clean_username = username.strip().lower()
        if self.get_by_username(clean_username):
            raise ValueError(f"שם המשתמש '{clean_username}' כבר קיים במערכת.")

        uid = user_id or f"usr-{uuid.uuid4().hex[:8]}"
        hashed_pwd = generate_password_hash(password)

        clean_role = role.strip().upper()
        if clean_role not in ["PATIENT", "CLINICIAN"]:
            clean_role = "PATIENT"

        if not role_display:
            role_display = "רופא מומחה / קלינאי" if clean_role == "CLINICIAN" else "מטופל"

        if not avatar:
            avatar = "👨‍⚕️" if clean_role == "CLINICIAN" else "👤"

        now_iso = datetime.now(timezone.utc).isoformat()

        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO users (id, username, password_hash, name, role, role_display, avatar, created_at)
                    VALUES (:id, :username, :password_hash, :name, :role, :role_display, :avatar, :created_at)
                """),
                {
                    "id": uid,
                    "username": clean_username,
                    "password_hash": hashed_pwd,
                    "name": name.strip(),
                    "role": clean_role,
                    "role_display": role_display,
                    "avatar": avatar,
                    "created_at": now_iso,
                }
            )

        return {
            "id": uid,
            "username": clean_username,
            "name": name.strip(),
            "role": clean_role,
            "role_display": role_display,
            "avatar": avatar,
        }

    def get_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        """Retrieves user row by username (case-insensitive)."""
        clean_username = username.strip().lower()
        with self.engine.connect() as conn:
            row = conn.execute(
                text("SELECT * FROM users WHERE LOWER(username) = :u"),
                {"u": clean_username}
            ).mappings().fetchone()
            if row:
                return dict(row)
            return None

    def get_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves user row by unique user_id."""
        with self.engine.connect() as conn:
            row = conn.execute(
                text("SELECT * FROM users WHERE id = :uid"),
                {"uid": user_id.strip()}
            ).mappings().fetchone()
            if row:
                return dict(row)
            return None

    def authenticate(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        """
        Validates username and hashed password.
        Returns user dictionary (without password_hash) upon success, None otherwise.
        """
        user = self.get_by_username(username) or self.get_by_id(username)
        if not user:
            return None

        pwd_hash = user.get("password_hash")
        if pwd_hash and check_password_hash(pwd_hash, password):
            return {
                "id": user["id"],
                "username": user["username"],
                "name": user["name"],
                "role": user["role"],
                "role_display": user.get("role_display", "משתמש"),
                "avatar": user.get("avatar", "👤"),
            }
        return None

    def list_users(self) -> List[Dict[str, Any]]:
        """Lists all registered users (sanitized without password hashes)."""
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT id, username, name, role, role_display, avatar, created_at FROM users")).mappings().all()
            return [dict(r) for r in rows]


# Global singleton instance for easy access across the Flask app
_user_store: Optional[UserStore] = None


def init_user_store(db_uri: str) -> UserStore:
    """Initializes and seeds the global UserStore."""
    global _user_store
    _user_store = UserStore(db_uri)
    try:
        _user_store.seed_demo_users()
    except Exception as e:
        print(f"[AUTH] Note during demo users seed: {e}")
    return _user_store


def get_user_store() -> UserStore:
    """Retrieves current UserStore singleton or creates default."""
    global _user_store
    if _user_store is None:
        _user_store = UserStore()
        try:
            _user_store.seed_demo_users()
        except Exception:
            pass
    return _user_store


def find_user(identifier: str) -> Optional[Dict[str, Any]]:
    """Finds user by id or username from persistent DB or DEMO_USERS."""
    store = get_user_store()
    u = store.get_by_username(identifier) or store.get_by_id(identifier)
    if u:
        return {
            "id": u["id"],
            "username": u["username"],
            "name": u["name"],
            "role": u["role"],
            "role_display": u.get("role_display", "משתמש"),
            "avatar": u.get("avatar", "👤"),
        }

    identifier_clean = identifier.strip().lower()
    for demo in DEMO_USERS.values():
        if demo["id"].lower() == identifier_clean or demo["username"].lower() == identifier_clean:
            return demo
    return None


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    """Authenticates credentials against persistent UserStore."""
    return get_user_store().authenticate(username, password)


def register_user(
    name: str,
    username: str,
    password: str,
    role: str = "PATIENT",
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Validates registration parameters and inserts user.
    Returns (success, message, user_dict).
    """
    if not name or not name.strip():
        return False, "נא להזין שם מלא.", None
    if not username or not username.strip():
        return False, "נא להזין שם משתמש.", None
    if not password or len(password) < 3:
        return False, "הסיסמה חייבת להכיל לפחות 3 תווים.", None

    store = get_user_store()
    if store.get_by_username(username):
        return False, f"שם המשתמש '{username}' כבר קיים במערכת.", None

    try:
        user = store.create_user(
            username=username,
            password=password,
            name=name,
            role=role,
        )
        return True, "ההרשמה בוצעה בהצלחה!", user
    except Exception as e:
        return False, f"שגיאה בעת ההרשמה: {str(e)}", None


def get_current_user() -> Optional[Dict[str, Any]]:
    """Retrieves currently logged in user dictionary from session."""
    return session.get("user")


def login_user(user: Dict[str, Any]) -> None:
    """Stores user identity in Flask session."""
    session["user"] = {
        "id": user["id"],
        "username": user.get("username", user["id"]),
        "name": user.get("name", user["id"]),
        "role": user.get("role", "PATIENT"),
        "role_display": user.get("role_display", "מטופל"),
        "avatar": user.get("avatar", "👤"),
    }


def logout_user() -> None:
    """Clears user session."""
    session.pop("user", None)


def login_required(f):
    """Decorator ensuring route can only be accessed by authenticated users."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not get_current_user():
            flash("יש להתחבר כדי לגשת לעמוד זה.", "warning")
            return redirect(url_for("login_view", next=request.path))
        return f(*args, **kwargs)
    return decorated_function


def role_required(required_role: str):
    """Decorator ensuring current user possesses specified clinical role."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_current_user()
            if not user:
                flash("יש להתחבר כדי לגשת לעמוד זה.", "warning")
                return redirect(url_for("login_view", next=request.path))
            if user.get("role") != required_role:
                flash(f"אין לך הרשאה מתאימה ({required_role}) לביצוע פעולה זו.", "danger")
                return redirect(url_for("dashboard_view"))
            return f(*args, **kwargs)
        return decorated_function
    return decorator
