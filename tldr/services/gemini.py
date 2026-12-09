"""
Talks to Google's Gemini API (free tier), for /ask.

Two jobs:
  - embed(): turn texts into embeddings (lists of 768 numbers describing what
    each text is about), so the database can find related articles.
  - generate(): write an answer from a prompt.

The API key comes from the GEMINI_API_KEY environment variable (GitHub
Secrets, Vercel's Environment Variables, or your .env file) and is never
written in the code. It's sent in a request header rather than the web
address, so it can't leak into error messages or logs.

Free-tier models change every few months, so the model names can be changed
with environment variables without touching the code. The embedding model and
its size (768) must stay the same as the database's (see supabase/schema.sql):
articles embedded by different models can't be compared.
"""

import os

import requests

API = "https://generativelanguage.googleapis.com/v1beta"
EMBEDDING_MODEL = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_SIZE = 768  # must match vector(768) in supabase/schema.sql
ANSWER_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_TEXTS_PER_REQUEST = 100  # Gemini's limit for one batch of embeddings


class GeminiError(Exception):
    """Gemini answered with an error, e.g. a wrong key or too many requests (429)."""

    def __init__(self, status, text):
        super().__init__(f"Gemini error {status}: {text[:300]}")
        self.status = status


def api_key():
    """The key, or None if it isn't set (then /ask is switched off)."""
    return os.environ.get("GEMINI_API_KEY", "").strip() or None


def _post(path, body, timeout):
    response = requests.post(f"{API}/{path}", json=body, timeout=timeout,
                             headers={"x-goog-api-key": api_key()})
    if not response.ok:
        raise GeminiError(response.status_code, response.text)
    return response.json()


def embed(texts, for_question=False):
    """
    Embeddings for a list of texts, in the same order.

    Gemini makes slightly different embeddings for questions and for the
    documents that answer them (the "task type"), which makes search better.
    """
    task = "RETRIEVAL_QUERY" if for_question else "RETRIEVAL_DOCUMENT"
    embeddings = []
    # Send up to 100 texts per request instead of one request per text.
    for start in range(0, len(texts), MAX_TEXTS_PER_REQUEST):
        batch = texts[start:start + MAX_TEXTS_PER_REQUEST]
        body = {"requests": [{"model": f"models/{EMBEDDING_MODEL}",
                              "content": {"parts": [{"text": text}]},
                              "taskType": task,
                              "outputDimensionality": EMBEDDING_SIZE} for text in batch]}
        result = _post(f"models/{EMBEDDING_MODEL}:batchEmbedContents", body, timeout=60)
        embeddings += [item["values"] for item in result["embeddings"]]
    return embeddings


def generate(instructions, prompt):
    """
    Ask the model to write something. `instructions` are the rules it must
    follow (the "system instruction"); `prompt` is the actual request.
    Returns the text, or "" if the model gave no answer.
    """
    body = {
        "systemInstruction": {"parts": [{"text": instructions}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        # Room for the model's "thinking" as well as a short answer.
        "generationConfig": {"maxOutputTokens": 2048},
    }
    result = _post(f"models/{ANSWER_MODEL}:generateContent", body, timeout=45)
    candidates = result.get("candidates") or [{}]
    parts = candidates[0].get("content", {}).get("parts", [])
    # Skip the model's "thought" parts, keep only the answer.
    return "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
