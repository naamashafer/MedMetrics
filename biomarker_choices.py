"""Choices shown on the manual entry form.

Labels follow the notation printed on lab reports so a patient can match
rows from their own report. `name` is the stored biomarker name.

The clinical reference table still covers six biomarkers. Everything else
can be recorded here and is evaluated later, the same way an imported row is.
"""

OTHER_BIOMARKER = "__other__"

BIOMARKER_CHOICES = [
    {"group": "סוכר", "name": "Glucose", "label": "GLUCOSE", "unit": "mg/dL"},
    {"group": "סוכר", "name": "HbA1c", "label": "HbA1c", "unit": "%"},
    {"group": "שומנים בדם", "name": "Total Cholesterol", "label": "CHOLESTEROL TOTAL", "unit": "mg/dL"},
    {"group": "שומנים בדם", "name": "LDL Cholesterol", "label": "LDL-C", "unit": "mg/dL"},
    {"group": "שומנים בדם", "name": "HDL Cholesterol", "label": "HDL-C", "unit": "mg/dL"},
    {"group": "שומנים בדם", "name": "Triglycerides", "label": "TRIGLYCERIDES", "unit": "mg/dL"},
    {"group": "ספירת דם", "name": "Hemoglobin", "label": "HGB", "unit": "g/dL"},
    {"group": "ספירת דם", "name": "Hematocrit", "label": "HCT", "unit": "%"},
    {"group": "ספירת דם", "name": "RBC", "label": "RBC", "unit": "10^6/uL"},
    {"group": "ספירת דם", "name": "WBC", "label": "WBC", "unit": "10^3/uL"},
    {"group": "ספירת דם", "name": "Platelets", "label": "PLT", "unit": "10^3/uL"},
    {"group": "ספירת דם", "name": "MCV", "label": "MCV", "unit": "fL"},
    {"group": "ספירת דם", "name": "MCH", "label": "MCH", "unit": "pg"},
    {"group": "ספירת דם", "name": "MCHC", "label": "MCHC", "unit": "g/dL"},
    {"group": "ספירת דם", "name": "RDW", "label": "RDW", "unit": "%"},
    {"group": "ספירת דם", "name": "Neutrophils", "label": "NEUT %", "unit": "%"},
    {"group": "ספירת דם", "name": "Lymphocytes", "label": "LYMPH %", "unit": "%"},
    {"group": "ספירת דם", "name": "Monocytes", "label": "MONO %", "unit": "%"},
    {"group": "ספירת דם", "name": "Eosinophils", "label": "EOS %", "unit": "%"},
    {"group": "ספירת דם", "name": "Basophils", "label": "BASO %", "unit": "%"},
    {"group": "כליות ומלחים", "name": "Serum Creatinine", "label": "CREATININE", "unit": "mg/dL"},
    {"group": "כליות ומלחים", "name": "Urea", "label": "UREA", "unit": "mg/dL"},
    {"group": "כליות ומלחים", "name": "eGFR", "label": "eGFR", "unit": "mL/min"},
    {"group": "כליות ומלחים", "name": "Sodium", "label": "NA", "unit": "mEq/L"},
    {"group": "כליות ומלחים", "name": "Potassium", "label": "K", "unit": "mEq/L"},
    {"group": "כליות ומלחים", "name": "Chloride", "label": "CL", "unit": "mEq/L"},
    {"group": "כליות ומלחים", "name": "Calcium", "label": "CA", "unit": "mg/dL"},
    {"group": "כליות ומלחים", "name": "Phosphorus", "label": "PHOSPHORUS", "unit": "mg/dL"},
    {"group": "כליות ומלחים", "name": "Uric Acid", "label": "URIC ACID", "unit": "mg/dL"},
    {"group": "כבד", "name": "ALT", "label": "ALT (GPT)", "unit": "IU/L"},
    {"group": "כבד", "name": "AST", "label": "AST (GOT)", "unit": "IU/L"},
    {"group": "כבד", "name": "ALP", "label": "ALK. PHOSPHATASE", "unit": "IU/L"},
    {"group": "כבד", "name": "GGT", "label": "GGT", "unit": "IU/L"},
    {"group": "כבד", "name": "Total Bilirubin", "label": "BILIRUBIN TOTAL", "unit": "mg/dL"},
    {"group": "כבד", "name": "Albumin", "label": "ALBUMIN", "unit": "g/dL"},
    {"group": "כבד", "name": "Total Protein", "label": "PROTEIN TOTAL", "unit": "g/dL"},
    {"group": "בלוטת התריס", "name": "TSH", "label": "TSH", "unit": "mIU/L"},
    {"group": "בלוטת התריס", "name": "Free T4", "label": "FT4", "unit": "ng/dL"},
    {"group": "בלוטת התריס", "name": "Free T3", "label": "FT3", "unit": "pg/mL"},
    {"group": "ברזל וויטמינים", "name": "Ferritin", "label": "FERRITIN", "unit": "ng/mL"},
    {"group": "ברזל וויטמינים", "name": "Iron", "label": "IRON", "unit": "ug/dL"},
    {"group": "ברזל וויטמינים", "name": "Transferrin", "label": "TRANSFERRIN", "unit": "mg/dL"},
    {"group": "ברזל וויטמינים", "name": "Vitamin B12", "label": "VITAMIN B12", "unit": "pg/mL"},
    {"group": "ברזל וויטמינים", "name": "Vitamin D", "label": "VITAMIN D (25-OH)", "unit": "ng/mL"},
    {"group": "ברזל וויטמינים", "name": "Folic Acid", "label": "FOLIC ACID", "unit": "ng/mL"},
    {"group": "לב ודלקת", "name": "Blood Pressure Systolic", "label": "BP SYSTOLIC", "unit": "mmHg"},
    {"group": "לב ודלקת", "name": "Blood Pressure Diastolic", "label": "BP DIASTOLIC", "unit": "mmHg"},
    {"group": "לב ודלקת", "name": "Heart Rate", "label": "PULSE", "unit": "bpm"},
    {"group": "לב ודלקת", "name": "CRP", "label": "CRP", "unit": "mg/L"},
    {"group": "לב ודלקת", "name": "ESR", "label": "ESR", "unit": "mm/h"},
]


# Adult ranges kept with the form catalog. They do not decide risk.
# normal_min/normal_max are the interval shown as תקין.
REFERENCE_RANGES = {
    "Glucose": (70, 99, 125, 54, 300),
    "HbA1c": (4.0, 5.6, 6.4, 3.0, 10.0),
    "Total Cholesterol": (120, 199, 239, 80, 320),
    "LDL Cholesterol": (40, 99, 159, 20, 400),
    "HDL Cholesterol": (40, 90, 120, 20, 200),
    "Triglycerides": (30, 149, 199, 10, 500),
    "Hemoglobin": (12.0, 16.0, 17.5, 7.0, 20.0),
    "Hematocrit": (36, 50, 55, 20, 65),
    "RBC": (4.2, 5.9, 6.5, 2.5, 8.0),
    "WBC": (4.5, 11.0, 15.0, 1.0, 30.0),
    "Platelets": (150, 400, 500, 20, 1000),
    "MCV": (80, 96, 105, 60, 130),
    "MCH": (27, 33, 36, 18, 45),
    "MCHC": (32, 36, 38, 24, 42),
    "RDW": (11.5, 14.5, 17.0, 8.0, 25.0),
    "Neutrophils": (40, 70, 80, 10, 95),
    "Lymphocytes": (20, 40, 50, 5, 80),
    "Monocytes": (2, 8, 12, 0, 30),
    "Eosinophils": (1, 4, 8, 0, 25),
    "Basophils": (0, 1, 2, 0, 10),
    "Serum Creatinine": (0.6, 1.3, 1.7, 0.3, 4.0),
    "Urea": (15, 45, 60, 2, 150),
    "eGFR": (90, 140, 160, 15, 200),
    "Sodium": (136, 145, 150, 120, 160),
    "Potassium": (3.5, 5.1, 5.5, 2.5, 6.5),
    "Chloride": (98, 107, 112, 80, 125),
    "Calcium": (8.5, 10.5, 11.5, 6.5, 14.0),
    "Phosphorus": (2.5, 4.5, 5.5, 1.0, 10.0),
    "Uric Acid": (3.5, 7.2, 8.5, 1.0, 15.0),
    "ALT": (7, 35, 70, 2, 500),
    "AST": (10, 40, 80, 2, 500),
    "ALP": (40, 129, 200, 10, 1000),
    "GGT": (8, 61, 120, 1, 500),
    "Total Bilirubin": (0.2, 1.2, 2.0, 0, 15),
    "Albumin": (3.5, 5.0, 5.5, 1.5, 7.0),
    "Total Protein": (6.0, 8.3, 9.0, 3.0, 12.0),
    "TSH": (0.4, 4.5, 10.0, 0.01, 50),
    "Free T4": (0.8, 1.8, 2.5, 0.2, 6.0),
    "Free T3": (2.3, 4.2, 6.0, 0.5, 15),
    "Ferritin": (15, 300, 400, 5, 1000),
    "Iron": (60, 170, 200, 15, 400),
    "Transferrin": (200, 360, 420, 50, 600),
    "Vitamin B12": (200, 900, 1200, 80, 2000),
    "Vitamin D": (30, 100, 120, 10, 200),
    "Folic Acid": (3, 17, 25, 1, 50),
    "Blood Pressure Systolic": (90, 119, 129, 70, 180),
    "Blood Pressure Diastolic": (60, 79, 89, 40, 120),
    "Heart Rate": (60, 100, 120, 30, 180),
    "CRP": (0, 5, 10, 0, 100),
    "ESR": (0, 20, 40, 0, 120),
}


def choice_names():
    return {item["name"] for item in BIOMARKER_CHOICES}


def range_for(biomarker_name):
    """Return the shared reference range for a listed biomarker, by name or report label."""
    wanted = str(biomarker_name or "").strip().lower()
    if not wanted:
        return None
    for item in BIOMARKER_CHOICES:
        if wanted in (item["name"].lower(), item["label"].lower()):
            bounds = REFERENCE_RANGES.get(item["name"])
            if not bounds:
                return None
            normal_min, normal_max, borderline_max, critical_min, critical_max = bounds
            return {
                "name": item["name"],
                "unit": item["unit"],
                "normal_min": float(normal_min),
                "normal_max": float(normal_max),
                "borderline_max": float(borderline_max),
                "critical_min": float(critical_min),
                "critical_max": float(critical_max),
                "authority": "adult reference range",
            }
    return None


def unit_for(name):
    for item in BIOMARKER_CHOICES:
        if item["name"] == name:
            return item["unit"]
    return ""


def lab_label(name):
    """Report notation for a stored biomarker name. Unknown names stay as entered."""
    wanted = str(name or "").strip().lower()
    for item in BIOMARKER_CHOICES:
        if item["name"].lower() == wanted:
            return item["label"]
    return name


def matching_names(text):
    """Stored names whose report label or name matches a search phrase."""
    needle = " ".join(str(text or "").lower().split())
    if len(needle) < 2:
        return []
    found = []
    for item in BIOMARKER_CHOICES:
        label = item["label"].lower()
        name = item["name"].lower()
        if needle == label or needle == name or needle in label or needle in name:
            found.append(item["name"])
    return found
