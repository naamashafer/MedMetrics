---
name: medmetrics-evaluator
description: מיומנות להערכת ביומרקרים קליניים, זיהוי חריגות ואימות טווחי נורמה רפואיים
---

# MedMetrics Biomarker Evaluator Skill

מיומנות זו מיועדת להנחיית סוכן ה-AI ומהנדסי המערכת בהערכת בדיקות מעבדה וביומרקרים רפואיים בהתאם לפרוטוקולים קליניים:

## 1. טווחי ייחוס תקניים (Reference Ranges)
בעת בדיקת ביומרקר, יש להשוות את הערך לטווח התקין:
- **Glucose (Fasting)**: 70 - 99 mg/dL (תקין), 100 - 125 mg/dL (טרום סוכרת), 126+ mg/dL (סוכרת).
- **HbA1c**: פחות מ-5.7% (תקין), 5.7% - 6.4% (טרום סוכרת), 6.5%+ (סוכרת).
- **Total Cholesterol**: פחות מ-200 mg/dL (רצוי), 200 - 239 mg/dL (גבולי), 240+ mg/dL (גבוה).
- **Blood Pressure (Systolic/Diastolic)**: פחות מ-120/80 mmHg (תקין), 120-129/<80 (מוגבר), 130+/80+ (יתר לחץ דם).

## 2. מבנה פלט הערכה מובנה (Evaluation Schema)
הערכת הסוכן חייבת תמיד להחזיר JSON מובנה:
- `risk_level`: אחת מהרמות הבאות בלבד: `NORMAL`, `BORDERLINE`, `ELEVATED`, `CRITICAL`.
- `reference_range`: אובייקט עם `min`, `max`, ו-`unit`.
- `clinical_summary`: הסבר קצר ומנומק בשפה ברורה.
- `rag_sources`: רשימת מקורות וציטוטים ממאגר ה-RAG הקליני.
- `requires_physician_alert`: ערך בוליאני (`true` אם הערך ברמת `ELEVATED` או `CRITICAL`).

## 3. ערכים שמקורם בדוח PDF
- שורת מעבדה בלי שם ומספר לא נרשמת ולכן לא מקבלת רמת סיכון.
- Glucose, HbA1c, Total Cholesterol, Blood Pressure, Creatinine ו-ALT מוערכים לפי הטבלה בסעיף 1, אחרי המרה ליחידה התקנית.
- כל מדד אחר מוערך רק מסוכן הרקע דרך Gemini. התשובה חייבת את אותה סכימת JSON. סטטוס ההערכה הוא `REQUIRES_REVIEW` גם כשהרמה `NORMAL`, כי הטווח לא הגיע מהטבלה הקלינית.
- אם Gemini לא החזיר JSON תקין, לא נקבעת רמת סיכון והרשומה נשארת ממתינה לרופא.
