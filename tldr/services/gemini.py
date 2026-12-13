"""
Talks to Google's Gemini API (free tier), for /ask and the Sunday podcast.

Three jobs:
  - embed(): turn texts into embeddings (lists of 768 numbers describing what
    each text is about), so the database can find related articles.
  - generate(): write an answer from a prompt.
  - speak(): read a text aloud.

The API key comes from the GEMINI_API_KEY environment variable (GitHub
Secrets, Vercel's Environment Variables, or your .env file) and is never
written in the code. It's sent in a request header rather than the web
address, so it can't leak into error messages or logs.

Free-tier models change every few months, so the model names can be changed
with environment variables without touching the code. The embedding model and
its size (768) must stay the same as the database's (see supabase/schema.sql):
articles embedded by different models can't be compared.
"""

import base64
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


def generate(instructions, prompt, max_tokens=2048, model=None, timeout=45, images=()):
    """
    Ask the model to write something. `instructions` are the rules it must
    follow (the "system instruction"); `prompt` is the actual request.
    Returns the text, or "" if the model gave no answer. `max_tokens` limits its
    length: 100 tokens is about 75 words. `model` is ANSWER_MODEL unless you choose another.
    `images` are .jpg files (as bytes) for it to look at.
    """
    pictures = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image).decode()}} for image in images]
    body = {
        "systemInstruction": {"parts": [{"text": instructions}]},
        "contents": [{"role": "user", "parts": pictures + [{"text": prompt}]}],
        # Room for the model's "thinking" as well as a short answer.
        "generationConfig": {"maxOutputTokens": max_tokens},
    }
    result = _post(f"models/{model or ANSWER_MODEL}:generateContent", body, timeout=timeout)
    candidates = result.get("candidates") or [{}]
    parts = candidates[0].get("content", {}).get("parts", [])
    # Skip the model's "thought" parts, keep only the answer.
    return "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()


def speak(text, style, voice, model):
    """
    Read `text` aloud. `style` says how, e.g. "Upbeat and friendly". It's sent
    separately from the text: put together, the voice sometimes reads it out too.
    `voice` is one of Gemini's voices, e.g. "Puck".
    Returns the sound as the bytes of a .wav file.
    """
    body = {
        "contents": [{"parts": [{"text": text, "speechMetadata": {"style": style}}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    result = _post(f"models/{model}:generateContent", body, timeout=300)
    candidates = result.get("candidates") or [{}]
    for part in candidates[0].get("content", {}).get("parts", []):
        if "inlineData" in part:
            return base64.b64decode(part["inlineData"]["data"])
    raise GeminiError(200, "no sound in the reply")
