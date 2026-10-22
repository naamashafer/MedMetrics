# Data & Event Model Specification - MedMetrics

## 1. עקרון ה-Event Sourcing
במערכת **MedMetrics**, מצב המערכת אינו נשמר באמצעות דריסת שורות (`UPDATE`), אלא מתועד כרצף אירועים עובדתיים בלתי משתנים (Immutable Event Stream).
כל שינוי במצב של מטופל או מדד רפואי נובע מקריאה עוקבת של האירועים הרלוונטיים (Event Hydration / Replay).

---

## 2. מבנה טבלת האירועים (Event Store Schema)

טבלה מרכזית בענן **MS SQL 2016 Express** ב-Somee.com (שרת `tvonaMiri.mssql.somee.com`, מסד נתונים `tvonaMiri`), לצד SQLite מקומי לפיתוח ובדיקות:

### סכמת T-SQL עבור MS SQL Server (Somee.com):
```sql
CREATE TABLE event_store (
    event_id VARCHAR(36) PRIMARY KEY,              -- מזהה ייחודי של האירוע (UUID)
    stream_id VARCHAR(64) NOT NULL,                 -- מזהה ה-Aggregate (למשל: patient_id או biomarker_id)
    stream_type VARCHAR(32) NOT NULL,               -- סוג האגרגט ('BIOMARKER', 'USER', 'EVALUATION')
    version INT NOT NULL,                           -- מספר גרסה של ה-stream למניעת התנגשויות (Optimistic Locking)
    event_type VARCHAR(64) NOT NULL,                -- שם האירוע (למשל: 'BiomarkerRecorded')
    payload NVARCHAR(MAX) NOT NULL,                 -- תוכן האירוע בפורמט JSON
    metadata NVARCHAR(MAX),                         -- נתוני מטא: user_id, correlation_id, timestamp
    created_at DATETIME2 DEFAULT GETUTCDATE()       -- תאריך ושעת יצירה ב-UTC
);

CREATE NONCLUSTERED INDEX idx_stream ON event_store(stream_id, version);
CREATE NONCLUSTERED INDEX idx_event_type ON event_store(event_type);
CREATE NONCLUSTERED INDEX idx_created_at ON event_store(created_at);

-- טבלת משתמשים ואימות (User Authentication & RBAC)
CREATE TABLE users (
    id VARCHAR(64) PRIMARY KEY,
    username VARCHAR(64) UNIQUE NOT NULL,
    password_hash VARCHAR(256) NOT NULL,
    name NVARCHAR(128) NOT NULL,
    role VARCHAR(32) NOT NULL,                       -- 'PATIENT' או 'CLINICIAN'
    role_display NVARCHAR(64) NOT NULL,
    avatar NVARCHAR(16) NOT NULL,
    created_at DATETIME2 DEFAULT GETUTCDATE()
);
CREATE UNIQUE NONCLUSTERED INDEX idx_users_username ON users(username);
```

### סכמת SQLite (לסביבת פיתוח ובדיקות מקומיות):
```sql
CREATE TABLE event_store (
    event_id TEXT PRIMARY KEY,
    stream_id TEXT NOT NULL,
    stream_type TEXT NOT NULL,
    version INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    payload TEXT NOT NULL,
    metadata TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_stream ON event_store(stream_id, version);
CREATE INDEX idx_event_type ON event_store(event_type);
```

---

## 3. קטלוג אירועי הדומיין (Domain Events Catalog)

### 3.1 אירוע: `BiomarkerRecorded`
מתרחש כאשר מטופל או רופא מזינים מדידה חדשה.
```json
{
  "event_type": "BiomarkerRecorded",
  "stream_id": "bio-98234-a1",
  "payload": {
    "biomarker_id": "bio-98234-a1",
    "patient_id": "usr-1001",
    "biomarker_name": "HbA1c",
    "value": 7.4,
    "unit": "%",
    "measured_at": "2026-10-12T14:30:00Z",
    "notes": "בדיקת דם שגרתית בצום"
  }
}
```

### 3.2 אירוע: `EvaluationRequested`
מתרחש בעת שליחת הרשומה לסוכן ה-AI בתהליך הרקע.
```json
{
  "event_type": "EvaluationRequested",
  "stream_id": "bio-98234-a1",
  "payload": {
    "biomarker_id": "bio-98234-a1",
    "queued_at": "2026-10-12T14:30:05Z"
  }
}
```

### 3.3 אירוע: `BiomarkerEvaluated`
מתרחש כאשר סוכן ה-AI מסיים את הבדיקה (RAG + Tavily).
```json
{
  "event_type": "BiomarkerEvaluated",
  "stream_id": "bio-98234-a1",
  "payload": {
    "biomarker_id": "bio-98234-a1",
    "risk_level": "ELEVATED",
    "status": "REQUIRES_REVIEW",
    "reference_range": {"min": 4.0, "max": 5.7, "unit": "%"},
    "clinical_summary": "ערך ה-HbA1c גבוה מהנורמה (7.4% לעומת עד 5.7%), מעיד על חוסר איזון סוכרתי ב-3 החודשים האחרונים.",
    "rag_citations": [
      {"source": "ADA Guidelines 2026", "excerpt": "HbA1c >= 6.5% is diagnostic criteria for diabetes"}
    ],
    "web_findings": "בדיקות סקר ממליצות על בחינת טיפול תרופתי וייעוץ תזונתי.",
    "confidence_score": 0.94,
    "evaluated_at": "2026-10-12T14:30:18Z"
  }
}
```

### 3.4 אירוע: `ClinicianReviewed`
מתרחש כאשר רופא סוקר את הממצא ומקבל החלטה רפואית.
```json
{
  "event_type": "ClinicianReviewed",
  "stream_id": "bio-98234-a1",
  "payload": {
    "biomarker_id": "bio-98234-a1",
    "clinician_id": "doc-502",
    "decision": "APPROVED",
    "clinician_notes": "מסכים עם הערכת ה-AI. יש להפנות להעמסת סוכר ומעקב דיאטנית.",
    "reviewed_at": "2026-10-12T16:10:00Z"
  }
}
```

### 3.5 אירוע: `LabReportImported`
מתרחש כאשר משתמש מאשר שורות שחולצו מדוח PDF. הקובץ עצמו לא נשמר.
```json
{
  "event_type": "LabReportImported",
  "stream_id": "report-44ab19c2",
  "payload": {
    "report_id": "report-44ab19c2",
    "patient_id": "usr-1001",
    "filename": "blood-tests.pdf",
    "sha256": "9f2c...",
    "biomarker_ids": ["bio-98234-a1"],
    "imported_at": "2026-10-21T18:40:00Z"
  }
}
```
כל מזהה ב-`biomarker_ids` הוא stream נפרד שמתחיל ב-`BiomarkerRecorded`. בהערות הבדיקה מופיע שם הדוח.

---

## 4. מודלי קריאה מרודדים (Read Model Projections)

לטובת ביצועים גבוהים בשאילתות (CQRS Queries), מנוע ה-Projections מעדכן טבלאות קריאה ייעודיות:

### טבלת `biomarkers_view`
טבלה המרכזת את המצב הנוכחי של כל מדד לשליפה ישירה למסכי משתמש:
- `biomarker_id` (PK)
- `patient_id`
- `biomarker_name`
- `value`
- `unit`
- `measured_at`
- `current_status` (`Pending`, `Evaluated`, `Reviewed`)
- `risk_level` (`Normal`, `Borderline`, `Elevated`, `Critical`)
- `ai_summary`
- `clinician_decision`
- `last_updated_at`

### טבלת `clinician_dashboard_stats`
טבלת נתונים אגרגטיביים עבור הדשבורד:
- `total_biomarkers_count`
- `pending_ai_evaluations`
- `pending_clinician_reviews`
- `critical_alerts_count`
- `distribution_by_risk` (JSON)

---

## 5. מאגר וקטורי (Vector Store Schema - RAG)

בתוך ChromaDB / FAISS נשמרים מסמכים רפואיים קליניים עם מטא-דאטה מובנה:

- **Collection Name**: `clinical_knowledge_base`
- **Document Content**: טקסט קליני של הנחיה רפואית / טווח תקין / השפעות גומלין.
- **Metadata**:
  - `biomarker`: שם המדד (`Glucose`, `HbA1c`, `Cholesterol` וכו')
  - `source`: מקור רפואי מוסמך (ADA, WHO, Mayo Clinic)
  - `target_population`: אוכלוסיית יעד (Adults, Pediatric, Diabetic)
  - `unit`: יחידת מידה תקנית
