# Test Plan & Quality Assurance - MedMetrics
## Specification-Driven Application Development (SDAD)

## 1. אסטרטגיית בדיקות ואימות (Testing Strategy & PIV Loop)
בהתאם לעקרונות שנלמדו בקורס, תהליך הפיתוח מלווה בלולאת **Plan -> Implement -> Validate (PIV)**, שבה כל Feature נבדק ומאומת כעצם שלם (Atomic Functional Unit).

הבדיקות מכסות 4 שכבות:
1. **Unit Tests**: בדיקת פקודות (Commands), שאילתות (Queries), ושינויי מצב באגרגטים.
2. **Integration Tests**: בדיקת עמידות מנגנון ה-Event Sourcing, שיחזור מצב (Event Replay), וסנכרון ה-Projections.
3. **AI Agent Tests**: בדיקת איכות השליפה הוקטורית (RAG), קריאות לכלים (MCP Tools), ורמת הדיוק של הסוכן.
4. **End-to-End (E2E) API Tests**: בדיקת תהליכי המשתמש המלאים דרך ממשקי ה-HTTP.

---

## 2. מפרט בדיקות קבלה (Acceptance Criteria - Given/When/Then)

### 2.1 תרחיש: הזנת ביומרקר חדש ורישום אירוע
- **Given**: משתמש מחובר מסוג מטופל.
- **When**: נשלחת פקודת `RecordBiomarker` עם ערך סוכר בצום 145 mg/dL.
- **Then**:
  - המערכת רושמת אירוע מסוג `BiomarkerRecorded` ב-Event Store בסטטוס 201 Created.
  - נוצר אירוע `EvaluationRequested` בתור העבודה.
  - מודל הקריאה מעודכן לרשומה חדשה בסטטוס `Pending`.

### 2.2 תרחיש: עיבוד סוכן ה-AI בתהליך רקע
- **Given**: רשומה חדשה מסוג `HbA1c` בערך 8.2%.
- **When**: סוכן ה-AI בתהליך הרקע דוגם את האירוע ומפעיל את ה-LangGraph Workflow.
- **Then**:
  - הסוכן שולף טווח תקין מה-Vector Store (ChromaDB).
  - הסוכן מזהה ערך חריג ומפעיל כלי MCP להעמקת המידע.
  - נרשם אירוע `BiomarkerEvaluated` עם רמת סיכון `ELEVATED` והסבר קליני מנומק.
  - מודל הקריאה מעדכן את הסטטוס ל-`Evaluated` ומציג את התובנה.

### 2.3 תרחיש: סקירת רופא וסגירת מעגל קליני
- **Given**: בדיקה שנבדקה על ידי ה-AI וממתינה לאישור בדשבורד הרופא.
- **When**: רופא שולח פקודת `ReviewBiomarker` עם אישור והמלצה קלינית.
- **Then**:
  - נרשם אירוע `ClinicianReviewed` ב-Event Store.
  - הסטטוס הסופי מתעדכן ל-`Reviewed`.
  - המטופל יכול לצפות בהמלצת הרופא במסך הפרטים שלו.

### 2.4 תרחיש: עמידות ושיחזור מצב (Event Replay)
- **Given**: בסיס נתוני הקריאה (Read Projections) נמחק לחלוטין.
- **When**: מופעל תהליך Rebuild Projections מקריאת כלל האירועים ב-Event Store לפי סדר זמנים.
- **Then**:
  - כל טבלאות הקריאה משוחזרות במדויק למצבן העדכני.
  - אין איבוד נתונים או חוסר עקביות.

### 2.5 תרחיש: ייבוא דוח PDF
- **Given**: משתמש מחובר מסוג מטופל, וקובץ PDF עם שכבת טקסט שמכילה `Glucose 145 mg/dL` וגם `Hemoglobin 13.2 g/dL`.
- **When**: נשלחת בקשת חילוץ ואז פקודת `ImportLabReport` רק על השורות שאושרו.
- **Then**:
  - החילוץ מחזיר 200 ואינו מוסיף אירועים.
  - הייבוא מחזיר 201, עם אירוע `LabReportImported` ואירוע `BiomarkerRecorded` לכל שורה.
  - מטופל ששולח `patient_id` של מטופל אחר מקבל 400.
  - קובץ שאינו PDF, או PDF בלי טקסט, מקבל 400.
  - גלוקוז מוערך מטבלת הנורמה. המוגלובין בלי תשובת Gemini תקינה נשאר `Pending` ובלי אירוע `BiomarkerEvaluated`.
  - מחיקת מודל הקריאה ושחזור מהאירועים מחזירים את אותן השורות.

---

## 3. מבנה סוויטת הבדיקות (Test Suite Structure)

```
tests/
├── test_full_pipeline.py   # CQRS, Event Replay, RAG, MCP tools/call, סוכן, חיפוש, API
└── test_ui_flows.py        # חמישה תהליכי המשתמש, התחברות, ייבוא PDF, סוכן שלא חוסם את הדף
```

הערכה מלאה בבדיקות נעשית בקריאה ישירה ל-`AIBackgroundWorker.process_pending_once()`. נתיבי ה-HTTP רק מדווחים שהסוכן ברקע יאסוף את המדדים.

---

## 4. מדדי הצלחה (Quality Metrics)
- **כיסוי בדיקות קוד**: מינימום 80% כיסוי ללוגיקה העסקית ול-CQRS Handlers.
- **שלמות אירועים (Auditability)**: 100% מפעולות השינוי במערכת מגובות באירוע מתאים ב-Event Store.
- **חוסר תלות של שרת ה-Web בסוכן**: תהליך ה-Flask אינו נחסם בעת פעולת ה-LLM של הסוכן.
