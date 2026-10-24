"""
ChromaDB Vector Store implementation for MedMetrics.
Manages ingestion of clinical knowledge documents and provides semantic similarity search.
"""

import logging
from typing import List, Dict, Any, Optional
from pathlib import Path
import chromadb
from chromadb.config import Settings
from rag.clinical_knowledge import CLINICAL_DOCUMENTS
from rag.embeddings import OfflineClinicalEmbeddingFunction

logger = logging.getLogger("vector_store")


class ClinicalVectorStore:
    def __init__(
        self,
        persist_directory: str = "vector_store",
        collection_name: str = "clinical_knowledge_base",
    ):
        self.persist_directory = persist_directory
        self.collection_name = collection_name
        self.embedding_function = OfflineClinicalEmbeddingFunction(dimension=128)

        if self.persist_directory == ":memory:":
            self.client = chromadb.Client()
        else:
            p = Path(self.persist_directory)
            p.mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(p))

        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=self.embedding_function,
            metadata={"description": "MedMetrics Clinical Reference Guidelines RAG"},
        )

        # Seed initial documents if collection is empty
        if self.collection.count() == 0:
            self._seed_initial_documents()

    def _seed_initial_documents(self):
        ids = [doc["id"] for doc in CLINICAL_DOCUMENTS]
        documents = [doc["content"] for doc in CLINICAL_DOCUMENTS]
        metadatas = [
            {
                "title": doc["title"],
                "source": doc["source"],
                "biomarker": doc["metadata"]["biomarker"],
                "category": doc["metadata"]["category"],
                "normal_min": float(doc["metadata"]["normal_min"]),
                "normal_max": float(doc["metadata"]["normal_max"]),
                "unit": doc["metadata"]["unit"],
                "authority": doc["metadata"]["authority"],
            }
            for doc in CLINICAL_DOCUMENTS
        ]

        self.collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )

    def search_guidelines(
        self,
        query: str,
        biomarker: Optional[str] = None,
        n_results: int = 2,
    ) -> List[Dict[str, Any]]:
        """
        Performs semantic similarity search over clinical documents.
        Supports optional metadata filtering by biomarker name.
        """
        where_filter = None
        if biomarker:
            clean_b = biomarker.lower().strip()
            where_filter = {"biomarker": clean_b}

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=n_results,
                where=where_filter,
            )
        except Exception:
            # Fallback without where filter if specific biomarker filter had no matches
            results = self.collection.query(
                query_texts=[query],
                n_results=n_results,
            )

        output: List[Dict[str, Any]] = []
        if not results or not results["documents"] or not results["documents"][0]:
            return output

        docs = results["documents"][0]
        metas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(docs)
        ids = results["ids"][0] if results.get("ids") else [""] * len(docs)
        distances = results["distances"][0] if results.get("distances") else [0.0] * len(docs)

        for doc_id, text, meta, dist in zip(ids, docs, metas, distances):
            output.append({
                "id": doc_id,
                "content": text,
                "metadata": meta,
                "similarity_score": round(1.0 - float(dist), 4) if dist is not None else 1.0,
            })

        return output

    def add_document(self, doc_id: str, content: str, metadata: Dict[str, Any]):
        self.collection.add(
            ids=[doc_id],
            documents=[content],
            metadatas=[metadata],
        )

    def count(self) -> int:
        return self.collection.count()

    def _patient_collection(self):
        try:
            return self.client.get_or_create_collection(
                name="patient_biomarkers",
                embedding_function=self.embedding_function,
                metadata={"description": "MedMetrics patient biomarker history"},
            )
        except Exception as exc:
            logger.warning("Resetting corrupted patient_biomarkers collection: %s", exc)
            try:
                self.client.delete_collection("patient_biomarkers")
            except Exception:
                pass
            return self.client.get_or_create_collection(
                name="patient_biomarkers",
                embedding_function=self.embedding_function,
                metadata={"description": "MedMetrics patient biomarker history"},
            )

    def reindex_patient_biomarkers(self, records: List[Dict[str, Any]]) -> None:
        """Replace the patient-history collection with the current read model."""
        try:
            collection = self._patient_collection()
            existing = collection.get()
            existing_ids = existing.get("ids") or []
            if existing_ids:
                collection.delete(ids=existing_ids)
        except Exception as exc:
            logger.warning("Could not clear patient collection, recreating fresh: %s", exc)
            try:
                self.client.delete_collection("patient_biomarkers")
            except Exception:
                pass
            collection = self._patient_collection()

        if not records:
            return
        try:
            collection.add(
                ids=[str(record["biomarker_id"]) for record in records],
                documents=[patient_document(record) for record in records],
                metadatas=[
                    {
                        "patient_id": str(record.get("patient_id") or ""),
                        "biomarker_name": str(record.get("biomarker_name") or ""),
                        "measured_at": str(record.get("measured_at") or ""),
                        "risk_level": str(record.get("risk_level") or ""),
                    }
                    for record in records
                ],
            )
        except Exception as exc:
            logger.warning("Could not reindex patient biomarkers in vector store: %s", exc)

    def search_patient_biomarkers(
        self,
        query: str,
        patient_id: Optional[str] = None,
        n_results: int = 50,
    ) -> List[Dict[str, Any]]:
        try:
            collection = self._patient_collection()
            total = collection.count()
        except Exception as exc:
            logger.warning("Could not access patient collection for search: %s", exc)
            return []
        if total == 0 or not query.strip():
            return []
        query_args = {
            "query_texts": [expand_clinical_query(query)],
            "n_results": min(n_results, total),
        }
        if patient_id:
            query_args["where"] = {"patient_id": patient_id}
        try:
            results = collection.query(**query_args)
        except Exception:
            query_args.pop("where", None)
            results = collection.query(**query_args)
        output: List[Dict[str, Any]] = []
        if not results or not results.get("ids") or not results["ids"][0]:
            return output
        for doc_id, meta in zip(results["ids"][0], results.get("metadatas", [[{}]])[0]):
            if patient_id and str((meta or {}).get("patient_id") or "") != patient_id:
                continue
            output.append({"id": doc_id, "metadata": meta or {}})
        return output


_PATIENT_ALIASES = (
    ("glucose", "glucose fasting sugar סוכר גלוקוז"),
    ("hba1c", "hba1c hemoglobin a1c המוגלובין מסוכרר"),
    ("cholesterol", "cholesterol lipid כולסטרול"),
    ("blood pressure", "blood pressure systolic לחץ דם"),
    ("creatinine", "creatinine kidney קריאטינין כליות"),
    ("alt", "alt liver enzyme sgpt כבד"),
    ("hemoglobin", "hemoglobin המוגלובין"),
    ("ldl", "ldl cholesterol כולסטרול"),
    ("tsh", "tsh thyroid"),
)


def expand_clinical_query(query: str) -> str:
    extras = []
    lowered = query.lower()
    for _key, words in _PATIENT_ALIASES:
        tokens = words.split()
        if any(token in query or token.lower() in lowered for token in tokens):
            extras.append(words)
    return f"{query} {' '.join(extras)}".strip()


def patient_document(record: Dict[str, Any]) -> str:
    name = str(record.get("biomarker_name") or "")
    lowered = name.lower()
    extras = [words for key, words in _PATIENT_ALIASES if key in lowered]
    return " ".join([
        name,
        str(record.get("value") or ""),
        str(record.get("unit") or ""),
        str(record.get("notes") or ""),
        str(record.get("risk_level") or ""),
        str(record.get("measured_at") or ""),
        *extras,
    ])
