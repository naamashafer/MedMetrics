# System Architecture Document - MedMetrics

## 1. מבט-על על המערכת (System Overview)
פלטפורמת **MedMetrics** מתוכננת בתבנית מודולרית מתקדמת המפרידה באופן מוחלט בין פעולות כתיבה (Commands) לפעולות קריאה (Queries), מיישמת רישום אירועים בלתי משתנה (Event Sourcing), ומפעילה סוכן תבוני אוטונומי (Deep Agent) בתהליך רקע ייעודי.

---

## 2. תרשים מרכיבי המערכת (High-Level Architecture)

```mermaid
flowchart TB
  subgraph clients [משתמשי המערכת]
    patientUser["מטופל (Patient)"]
    doctorUser["רופא / קלינאי (Clinician)"]
  end

  subgraph webTier [שכבת ה-Web וה-API - Flask]
    authController["בקרת אימות והרשאות (Auth)"]
    commandRouter["נתב פקודות (Command API)"]
    queryRouter["נתב שאילתות (Query API)"]
  end

  subgraph cqrsTier [שכבת CQRS ו-Event Sourcing]
    commandHandlers["מטפלי פקודות (Command Handlers)"]
    eventStore[("מאגר אירועים (Event Store - Somee Cloud)")]
    projectionEngine["מנוע היטלים (Projection Engine)"]
    readDatabase[("בסיס נתוני קריאה (Read Projections DB)")]
    queryHandlers["מטפלי שאילתות (Query Handlers)"]
  end

  subgraph agentTier [סוכן AI אוטונומי - תהליך רקע עצמאי]
    eventPoller["דוגם אירועים חדשים (Event Poller / Worker)"]
    langGraphAgent["סוכן הערכה מבוסס LangGraph (Deep Agent)"]
    vectorStore[("מאגר וקטורי RAG (ChromaDB / FAISS)")]
    mcpClient["לקוח פרוטוקול MCP (MCP Client)"]
  end

  subgraph externalServices [שירותי ענן וכלים חיצוניים]
    tavilySearch["Tavily Search API"]
    medicalNormsTool["MCP Tool 1: טווחי נורמה קליניים"]
    literatureTool["MCP Tool 2: ספרות ומחקרים רפואיים"]
  end

  patientUser --> commandRouter
  patientUser --> queryRouter
  doctorUser --> commandRouter
  doctorUser --> queryRouter

  commandRouter --> commandHandlers
  commandHandlers --> eventStore
  eventStore --> projectionEngine
  projectionEngine --> readDatabase
  readDatabase --> queryHandlers
  queryHandlers --> queryRouter

  eventStore -.->|"דגימת אירוע חדש"| eventPoller
  eventPoller --> langGraphAgent
  langGraphAgent <-->|"שליפת ידע קליני"| vectorStore
  langGraphAgent <-->|"הפעלת כלים"| mcpClient
  mcpClient <--> medicalNormsTool
  mcpClient <--> literatureTool
  mcpClient <--> tavilySearch
  langGraphAgent -->|"רישום אירוע הערכה"| commandHandlers
```

---

## 3. מימוש תבניות CQRS ו-Event Sourcing

### 3.1 צד הכתיבה (Write / Command Side)
- כל פעולה המשנה את מצב המערכת מתחילה כ-`Command` מוגדר (כגון: `RecordBiomarkerCommand`, `EvaluateBiomarkerCommand`, `ReviewBiomarkerCommand`).
- ה-`CommandHandler` מאמת את הנתונים העסקיים ומייצר אירוע דומיין בלתי משתנה (`Domain Event`).
- האירוע נשמר ב-`Event Store` (בטבלת אירועים בענן Somee) בצורת Append-Only.

```mermaid
flowchart LR
  clientRequest["בקשת משתמש"] --> commandObj["אובייקט Command"]
  commandObj --> commandHandler["CommandHandler"]
  commandHandler --> validate{"אימות תקינות"}
  validate -- "תקין" --> domainEvent["אירוע דומיין (Event)"]
  domainEvent --> eventStoreDB[("Event Store (Somee)")]
  validate -- "שגוי" --> errorResponse["שגיאת אימות (400)"]
```

### 3.2 מנוע ההיטלים (Projections) וצד הקריאה (Read / Query Side)
- עם כניסת אירוע חדש, ה-`ProjectionEngine` מעדכן מודל קריאה מרודד (Denormalized Read Model) המותאם לשליפה מהירה ללא צורך בחישובי `JOIN` מורכבים.
- שאילתות משתמשים (כגון: `GetBiomarkerHistoryQuery`, `GetClinicianDashboardQuery`) פונות אך ורק ל-`QueryHandler` ששולף ישירות ממודל הקריאה.

---

## 4. ארכיטקטורת סוכן ה-AI האוטונומי (Autonomous Deep Agent)

### 4.1 תהליך הרצה עצמאי (Decoupled Background Process)
- הסוכן אינו מעכב את בקשות ה-HTTP של המשתמש. `POST /dashboard/run-ai-worker` ו-`POST /agent/process-pending` מחזירים מיד.
- `python app.py` מרים את הסוכן כ-`multiprocessing.Process` רק בתהליך ה-reloader שמגיש את Flask (`WERKZEUG_RUN_MAIN`). בדיקות לא מרימות תהליך.
- כאשר נוצר אירוע `BiomarkerRecorded` ואחריו `EvaluationRequested`, הסוכן דוגם את ה-Event Store ומעביר את הרשומה תהליך אבחון.
- Flask מרענן את מודל הקריאה כשמזהה האירוע האחרון ב-Event Store משתנה, כדי לראות הערכות שנכתבו בתהליך השני.

### 4.2 זרימת העבודה ב-LangGraph (State Graph)

```mermaid
flowchart TD
  startNode["התחלת הערכה (Start)"] --> loadContext["טעינת פרטי המטופל והביומרקר"]
  loadContext --> ragRetrieval["שליפה וקטורית RAG: טווחי נורמה ומאמרים"]
  ragRetrieval --> evaluateRisk{"האם הערך חריג או גבולי?"}
  evaluateRisk -- "חריג / דורש בירור" --> mcpSearch["קריאה לכלי MCP: חיפוש ברשת Tavily וספרות"]
  evaluateRisk -- "תקין מובהק" --> synthesizeReport["סיכום ממצאים קליניים"]
  mcpSearch --> synthesizeReport
  synthesizeReport --> confidenceCheck{"בדיקת רמת ביטחון (Confidence)"}
  confidenceCheck -- "ביטחון מספק" --> emitEvaluatedEvent["יצירת אירוע BiomarkerEvaluated"]
  confidenceCheck -- "ביטחון נמוך" --> flagForDoctor["סימון כדורש בדיקת רופא דחופה"]
  emitEvaluatedEvent --> endNode["סיום (End)"]
  flagForDoctor --> endNode
```

---

## 5. ארכיטקטורת שירותי MCP (Model Context Protocol)

Flask לא מפעיל כלים. תהליך הסוכן קורא ל-`MCPServer.handle_request` עם המתודה `tools/call`, וקורא את השדה `raw`.

1. **`clinical_reference_lookup`**: טבלת שישה מדדים (גלוקוז, HbA1c, כולסטרול, לחץ דם, קריאטינין, ALT). מחזיר `NORMAL`, `BORDERLINE`, `ELEVATED` או `CRITICAL`.
2. **`clinical_literature_search`**: חיפוש ספרות. אם מוגדר `TAVILY_API_KEY`, הקריאה ל-Tavily יושבת בתוך הכלי הזה בלבד.
3. שרת ה-JSON-RPC חשוף גם ב-`POST /mcp/jsonrpc` וב-stdio.

---

## 6. סטאק טכנולוגי (Technology Stack)
- **שפת פיתוח**: Python 3.11+
- **שרת אפליקציה**: Flask 3.x
- **Event Store & Read DB**: SQL Database (Somee.com MSSQL / SQLite לפיתוח)
- **מאגר וקטורי**: ChromaDB / FAISS
- **סוכן ו-RAG**: LangChain, LangGraph, OpenAI / HuggingFace Embeddings
- **אינטגרציית כלים**: FastMCP / Model Context Protocol
- **ניהול קוד**: Git & GitHub

## 7. ייבוא דוח מעבדה (PDF)

חילוץ ה-PDF הוא קריאה: `LabReportParser` מוציא טקסט עם `pypdf` ומחזיר שורות. הוא לא כותב ל-Event Store ולא קורא ל-LLM.

אחרי אישור המשתמש, `ImportLabReportCommand` מוסיף אירוע `LabReportImported` ואז `BiomarkerRecorded` לכל שורה. בקשת ה-HTTP מסתיימת כאן.

סוכן הרקע דוגם את האירועים. מדד שנמצא ב-`clinical_reference_lookup` מוערך מהטבלה. מדד שלא נמצא עובר חיפוש ספרות ב-MCP ואז בקשת JSON ל-Gemini. בלי JSON תקין לא נרשם `BiomarkerEvaluated`.
