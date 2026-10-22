# MedMetrics

מערכת למעקב אחרי מדדי מעבדה: Flask, CQRS, Event Sourcing, RAG, ושני כלי MCP. סוכן ההערכה רץ בתהליך נפרד ולא חוסם את בקשות הדפדפן.

## הרצה

```bash
python app.py
```

הפקודה מרימה את Flask ב-http://127.0.0.1:5000 ואת סוכן הרקע יחד. אחרי שה-reloader עולה, הסוכן דוגם מדדים שממתינים להערכה.

משתמשי הדמו: `dana` / `dana` (מטופלת), `dr_cohen` / `doc` (רופא).

## מסמכים

- [דרישות המוצר](docs/PRD.md)
- [ארכיטקטורה](docs/ARCHITECTURE.md)
- [מודל הנתונים](docs/DATA_MODEL.md)
- [תוכנית בדיקות](docs/TEST_PLAN.md)

## בדיקות

```bash
python -m unittest discover -s tests -v
```
