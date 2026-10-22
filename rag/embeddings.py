"""
Custom Embedding Function for MedMetrics Vector RAG.
Provides robust offline semantic vector embeddings using TF-IDF & character n-grams,
avoiding SSL certificate inspection errors or external network dependencies.
"""

from typing import List
import numpy as np
from chromadb.api.types import EmbeddingFunction, Documents, Embeddings
from sklearn.feature_extraction.text import TfidfVectorizer


class OfflineClinicalEmbeddingFunction(EmbeddingFunction):
    """
    Deterministic TF-IDF embedding function tailored for clinical terminology.
    Produces fixed-dimension normalized vectors without external downloads or SSL dependencies.
    """

    def __init__(self, dimension: int = 128):
        self.dimension = dimension
        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=self.dimension,
            lowercase=True,
        )
        # Pre-fit on a seed clinical corpus
        seed_corpus = [
            "fasting plasma glucose blood test prediabetes diabetes hyperglycemia hypoglycemia mg/dL",
            "glycated hemoglobin hba1c average blood glucose 3 months diabetes control percent",
            "total serum cholesterol lipid profile ldl hdl triglycerides cardiovascular ascvd mg/dL",
            "blood pressure hypertension systolic diastolic resting categories mmhg crisis",
            "serum creatinine renal kidney function egfr acute kidney injury ckd mg/dL",
            "alanine aminotransferase alt liver hepatic enzyme injury nafld hepatitis iu/L",
            "normal abnormal borderline elevated critical reference range clinical recommendations",
        ]
        self.vectorizer.fit(seed_corpus)

    @staticmethod
    def name() -> str:
        return "OfflineClinicalEmbeddingFunction"

    def get_config(self) -> dict:
        return {"dimension": self.dimension}

    @staticmethod
    def build_from_config(config: dict):
        return OfflineClinicalEmbeddingFunction(dimension=config.get("dimension", 128))

    def __call__(self, input: Documents) -> Embeddings:
        if not input:
            return []
        transformed = self.vectorizer.transform(input).toarray()
        # Ensure exact fixed dimension and pad/truncate if necessary
        results: List[List[float]] = []
        for row in transformed:
            if len(row) < self.dimension:
                padded = np.pad(row, (0, self.dimension - len(row)), "constant")
            else:
                padded = row[: self.dimension]
            # Normalize vector to unit length (L2 norm)
            norm = np.linalg.norm(padded)
            if norm > 0:
                padded = padded / norm
            results.append(padded.astype(float).tolist())
        return results
