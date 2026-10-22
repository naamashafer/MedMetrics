"""
Clinical Knowledge Base documents for MedMetrics Vector RAG.
Contains authoritative clinical practice guidelines (ADA, AHA, WHO, KDIGO, NCEP).
"""

CLINICAL_DOCUMENTS = [
    {
        "id": "guideline-glucose-fasting-ada",
        "biomarker": "glucose",
        "title": "American Diabetes Association (ADA) 2026 - Fasting Plasma Glucose Criteria",
        "source": "ADA Standards of Care in Diabetes",
        "content": (
            "Fasting Plasma Glucose (FPG) clinical interpretation:\n"
            "- Normal: 70 to 99 mg/dL (3.9 to 5.5 mmol/L).\n"
            "- Impaired Fasting Glucose (Prediabetes): 100 to 125 mg/dL (5.6 to 6.9 mmol/L).\n"
            "- Diabetes Mellitus provisional diagnosis: 126 mg/dL (7.0 mmol/L) or higher on two separate occasions.\n"
            "- Hypoglycemia: Below 70 mg/dL (<3.9 mmol/L), severe if below 54 mg/dL.\n"
            "Clinical actions: Values between 100-125 mg/dL require lifestyle intervention, HbA1c confirmation, "
            "and nutritional counseling. Values >=126 mg/dL warrant clinical evaluation for pharmacotherapy."
        ),
        "metadata": {
            "biomarker": "glucose",
            "category": "glycemic_control",
            "normal_min": 70.0,
            "normal_max": 99.0,
            "unit": "mg/dL",
            "authority": "ADA",
        },
    },
    {
        "id": "guideline-hba1c-ada",
        "biomarker": "hba1c",
        "title": "American Diabetes Association (ADA) - Glycated Hemoglobin (HbA1c) Standards",
        "source": "ADA Clinical Practice Recommendations",
        "content": (
            "Hemoglobin A1c (HbA1c) reflects average blood glucose over preceding 2-3 months:\n"
            "- Normal: Below 5.7% (<39 mmol/mol).\n"
            "- Prediabetes: 5.7% to 6.4% (39 to 47 mmol/mol).\n"
            "- Diabetes: 6.5% or higher (>=48 mmol/mol).\n"
            "- Critical / Poorly Controlled: 8.0% or higher, elevated risk of microvascular and macrovascular complications.\n"
            "Clinical actions: HbA1c 5.7%-6.4% indicates elevated risk of developing diabetes; re-test annually and initiate "
            "dietary modification. Values >=6.5% require formal diabetes management and endocrinology follow-up."
        ),
        "metadata": {
            "biomarker": "hba1c",
            "category": "glycemic_control",
            "normal_min": 4.0,
            "normal_max": 5.6,
            "unit": "%",
            "authority": "ADA",
        },
    },
    {
        "id": "guideline-cholesterol-total-ncep",
        "biomarker": "cholesterol",
        "title": "National Cholesterol Education Program (NCEP) - Total Serum Cholesterol Guidelines",
        "source": "NCEP Adult Treatment Panel III / AHA",
        "content": (
            "Total Cholesterol reference values for adult patients:\n"
            "- Desirable: Below 200 mg/dL (<5.18 mmol/L).\n"
            "- Borderline High: 200 to 239 mg/dL (5.18 to 6.19 mmol/L).\n"
            "- High (Hypercholesterolemia): 240 mg/dL or higher (>=6.22 mmol/L).\n"
            "Clinical actions: Borderline values warrant comprehensive lipid fractionation (LDL, HDL, Triglycerides) "
            "and 10-year ASCVD risk calculation. High values require therapeutic lifestyle changes and consideration of statin therapy."
        ),
        "metadata": {
            "biomarker": "cholesterol",
            "category": "lipid_profile",
            "normal_min": 120.0,
            "normal_max": 199.0,
            "unit": "mg/dL",
            "authority": "NCEP/AHA",
        },
    },
    {
        "id": "guideline-blood-pressure-aha",
        "biomarker": "blood_pressure",
        "title": "American Heart Association (AHA) - Blood Pressure Categories for Adults",
        "source": "AHA/ACC Clinical Practice Guidelines",
        "content": (
            "Resting Blood Pressure classification (Systolic / Diastolic):\n"
            "- Normal: Less than 120/80 mmHg.\n"
            "- Elevated: Systolic 120-129 mmHg AND Diastolic less than 80 mmHg.\n"
            "- Hypertension Stage 1: Systolic 130-139 mmHg OR Diastolic 80-89 mmHg.\n"
            "- Hypertension Stage 2: Systolic 140 mmHg or higher OR Diastolic 90 mmHg or higher.\n"
            "- Hypertensive Crisis: Systolic over 180 mmHg and/or Diastolic over 120 mmHg.\n"
            "Clinical actions: Stage 1 hypertension requires lifestyle assessment and 10-year risk assessment. "
            "Stage 2 hypertension typically requires immediate medical intervention with antihypertensive medications."
        ),
        "metadata": {
            "biomarker": "blood_pressure",
            "category": "cardiovascular",
            "normal_min": 90.0,
            "normal_max": 119.0,
            "unit": "mmHg",
            "authority": "AHA",
        },
    },
    {
        "id": "guideline-creatinine-kdigo",
        "biomarker": "creatinine",
        "title": "Kidney Disease: Improving Global Outcomes (KDIGO) - Serum Creatinine & Renal Function",
        "source": "KDIGO Clinical Practice Guideline",
        "content": (
            "Serum Creatinine clinical norms:\n"
            "- Adult Males: 0.74 to 1.35 mg/dL (65.4 to 119.3 umol/L).\n"
            "- Adult Females: 0.59 to 1.04 mg/dL (52.2 to 91.9 umol/L).\n"
            "- Elevated levels suggest acute kidney injury (AKI) or chronic kidney disease (CKD).\n"
            "Clinical actions: Elevated serum creatinine should trigger estimation of Glomerular Filtration Rate (eGFR), "
            "review of nephrotoxic medications, urinalysis, and hydration assessment."
        ),
        "metadata": {
            "biomarker": "creatinine",
            "category": "renal_function",
            "normal_min": 0.6,
            "normal_max": 1.3,
            "unit": "mg/dL",
            "authority": "KDIGO",
        },
    },
    {
        "id": "guideline-alt-liver-aasld",
        "biomarker": "alt",
        "title": "American Association for the Study of Liver Diseases (AASLD) - Alanine Aminotransferase (ALT)",
        "source": "AASLD Practice Guidelines",
        "content": (
            "Alanine Aminotransferase (ALT) liver enzyme reference values:\n"
            "- Normal Males: 29 to 33 IU/L or lower.\n"
            "- Normal Females: 19 to 25 IU/L or lower.\n"
            "- Mild to Moderate Elevation: 2 to 5 times upper limit of normal (suggests NAFLD, medication effect, viral hepatitis).\n"
            "- Severe Elevation: >1000 IU/L indicates acute hepatocellular injury (ischemic hepatitis, acute toxic necrosis).\n"
            "Clinical actions: Persistently elevated ALT requires abdominal ultrasound, alcohol/medication history, and viral hepatitis serology."
        ),
        "metadata": {
            "biomarker": "alt",
            "category": "hepatic_function",
            "normal_min": 7.0,
            "normal_max": 35.0,
            "unit": "IU/L",
            "authority": "AASLD",
        },
    },
]
