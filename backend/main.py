from __future__ import annotations

import io
import json
import logging
import os
import re
from functools import lru_cache
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pdfplumber
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSEOF
from postgrest.exceptions import APIError
from storage3.utils import StorageException
from supabase import create_client

load_dotenv()

logger = logging.getLogger(__name__)
api = FastAPI()


class SupabaseConfigurationError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def get_supabase_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
    if not url or not key:
        raise SupabaseConfigurationError(
            "SUPABASE_URL and a server-side Supabase key must be configured to save results."
        )
    parsed_url = urlsplit(url)
    if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
        raise SupabaseConfigurationError("SUPABASE_URL must be a valid HTTP or HTTPS URL.")
    return create_client(url, key)


def extract_text(file_bytes: bytes) -> str:
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        return "\n".join(
            page_text
            for page in pdf.pages
            if (page_text := page.extract_text())
        ).strip()


def parse_keywords(raw_keywords: str) -> list[dict]:
    try:
        keywords = json.loads(raw_keywords)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail="Keywords must be valid JSON.") from exc

    if not isinstance(keywords, list) or not keywords:
        raise HTTPException(status_code=422, detail="Add at least one keyword.")

    parsed = []
    seen = set()
    for item in keywords:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Each keyword must be an object.")

        word = item.get("keyword")
        weight = item.get("weight", 1)
        if not isinstance(word, str) or not word.strip():
            raise HTTPException(status_code=422, detail="Keywords cannot be empty.")
        if isinstance(weight, bool) or not isinstance(weight, int) or weight not in (1, 2, 3):
            raise HTTPException(status_code=422, detail="Keyword weights must be 1, 2, or 3.")

        word = re.sub(r"\s+", " ", word).strip()
        normalized_word = word.casefold()
        if normalized_word in seen:
            raise HTTPException(status_code=422, detail=f"Duplicate keyword: {word}.")
        seen.add(normalized_word)
        parsed.append({"keyword": word, "weight": weight})

    return parsed


def score_resume(text: str, keywords: list[dict]):
    normalized_text = re.sub(r"\s+", " ", text).casefold()
    results = []
    total_max = 0

    for keyword in keywords:
        word = keyword["keyword"]
        weight = keyword["weight"]
        normalized_word = re.sub(r"\s+", " ", word).casefold()
        pattern = re.compile(r"(?<!\w)" + re.escape(normalized_word) + r"(?!\w)")

        frequency = min(sum(1 for _ in pattern.finditer(normalized_text)), 3)
        weighted_score = frequency * weight
        max_possible = 3 * weight

        total_max += max_possible
        results.append(
            {
                "keyword": word,
                "weight": weight,
                "frequency": frequency,
                "weighted_score": weighted_score,
                "found": frequency > 0,
            }
        )

    final_score = (
        round(sum(result["weighted_score"] for result in results) / total_max * 100, 1)
        if total_max
        else 0
    )
    matched = [result for result in results if result["found"]]
    missed = [result for result in results if not result["found"]]
    return final_score, matched, missed, results


def persist_resume(
    filename: str,
    content: bytes,
    extracted_text: str,
    score: float,
    matched: list[dict],
):
    warnings = []
    try:
        client = get_supabase_client()
    except SupabaseConfigurationError:
        logger.warning("Supabase is not configured; analysis results will not be saved.")
        return None, [
            "Analysis completed, but results could not be saved. "
            "Check the backend Supabase configuration."
        ]

    try:
        client.storage.from_("resumes").upload(
            f"{uuid4().hex}-{filename}", content, {"content-type": "application/pdf"}
        )
    except (StorageException, httpx.HTTPError) as exc:
        logger.warning("Could not archive %s in Supabase storage: %s", filename, exc)
        warnings.append("One or more PDF files could not be archived in storage.")

    try:
        response = (
            client.table("resumes")
            .insert(
                {
                    "filename": filename,
                    "extracted_text": extracted_text,
                    "score": score,
                    "matched_keywords": [result["keyword"] for result in matched],
                }
            )
            .execute()
        )
    except (APIError, httpx.HTTPError) as exc:
        logger.warning("Could not save analysis for %s in Supabase: %s", filename, exc)
        warnings.append(
            "Analysis completed, but results could not be saved. Check the backend Supabase configuration."
        )
        return None, warnings

    records = response.data or []
    record_id = records[0].get("id") if records and isinstance(records[0], dict) else None
    if record_id is None:
        logger.warning("Supabase did not return a saved record ID for %s.", filename)
        warnings.append("Analysis completed, but the saved result could not be confirmed.")

    return record_id, warnings


@api.post("/upload")
async def upload(files: list[UploadFile] = File(...), keywords: str = Form(...)):
    keyword_list = parse_keywords(keywords)
    if not files:
        raise HTTPException(status_code=422, detail="Upload at least one PDF resume.")

    analyses = []
    for file in files:
        filename = re.split(r"[\\/]", file.filename or "")[-1]
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=422, detail=f"{filename or 'A file'} is not a PDF.")

        content = await file.read()
        if b"%PDF-" not in content[:1024]:
            raise HTTPException(status_code=422, detail=f"{filename} is not a valid PDF.")

        try:
            text = extract_text(content)
        except (PDFPasswordIncorrect, PDFSyntaxError, PSEOF, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail=f"{filename} could not be read. Check that the PDF is valid and not password-protected.",
            ) from exc

        if not text:
            raise HTTPException(
                status_code=422,
                detail=f"{filename} contains no selectable text. Scanned/image-only PDFs are not supported.",
            )

        score, matched, missed, breakdown = score_resume(text, keyword_list)
        analyses.append(
            {
                "filename": filename,
                "content": content,
                "text": text,
                "score": score,
                "matched": matched,
                "missed": missed,
                "breakdown": breakdown,
            }
        )

    results = []
    warnings = []
    for analysis in analyses:
        record_id, save_warnings = persist_resume(
            analysis["filename"],
            analysis["content"],
            analysis["text"],
            analysis["score"],
            analysis["matched"],
        )
        warnings.extend(save_warnings)
        results.append(
            {
                "id": record_id,
                "filename": analysis["filename"],
                "score": analysis["score"],
                "matched": analysis["matched"],
                "missed": analysis["missed"],
                "breakdown": analysis["breakdown"],
                "total_keywords": len(keyword_list),
            }
        )

    results.sort(key=lambda result: result["score"], reverse=True)
    return {"results": results, "warnings": list(dict.fromkeys(warnings))}


@api.get("/history")
async def history():
    try:
        data = (
            get_supabase_client()
            .table("resumes")
            .select("id, filename, score, matched_keywords, uploaded_at")
            .order("score", desc=True)
            .execute()
        )
    except (APIError, httpx.HTTPError, SupabaseConfigurationError) as exc:
        logger.warning("Resume history is unavailable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Resume history is unavailable. Check the backend Supabase configuration.",
        ) from exc
    return {"results": data.data}


app = CORSMiddleware(
    app=api,
    allow_origins=[
        "https://bhargavichoulkar988.github.io",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
