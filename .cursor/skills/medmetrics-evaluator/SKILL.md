---
name: medmetrics-evaluator
description: Skill for evaluating clinical biomarkers, detecting abnormalities, and checking medical reference ranges
---

# MedMetrics Biomarker Evaluator Skill

This skill guides the AI agent and the system engineers when they evaluate lab tests and medical biomarkers according to clinical protocols:

## 1. Standard Reference Ranges
When checking a biomarker, compare the value with the normal range:
- **Glucose (Fasting)**: 70 - 99 mg/dL (normal), 100 - 125 mg/dL (prediabetes), 126+ mg/dL (diabetes).
- **HbA1c**: below 5.7% (normal), 5.7% - 6.4% (prediabetes), 6.5%+ (diabetes).
- **Total Cholesterol**: below 200 mg/dL (desirable), 200 - 239 mg/dL (borderline), 240+ mg/dL (high).
- **Blood Pressure (Systolic/Diastolic)**: below 120/80 mmHg (normal), 120-129/<80 (elevated), 130+/80+ (hypertension).

## 2. Structured Evaluation Output (Evaluation Schema)
The agent evaluation must always return structured JSON:
- `risk_level`: only one of `NORMAL`, `BORDERLINE`, `ELEVATED`, `CRITICAL`.
- `reference_range`: an object with `min`, `max`, and `unit`.
- `clinical_summary`: a short, reasoned explanation in clear language.
- `rag_sources`: a list of sources and excerpts from the clinical RAG store.
- `requires_physician_alert`: a boolean (`true` when the level is `ELEVATED` or `CRITICAL`).

## 3. Values that come from a PDF report
- A lab line without a name and a number is not recorded, so it receives no risk level.
- Every biomarker follows the same path. First compare it with that patient's earlier results, then search the knowledge base and the web, then Gemini writes the same JSON schema.
- The evaluation status is `REQUIRES_REVIEW` even when the level is `NORMAL`.
- If Gemini did not return valid JSON, no risk level is assigned and the record stays pending. Do not return `NORMAL` as a default.
