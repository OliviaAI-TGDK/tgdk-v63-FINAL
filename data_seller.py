"""
secure_llm_client.py - saved as data_seller.py for your deploy
Legal version - no patient_data sale
"""

import os
import json
import base64
import logging
import requests
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception

from aes_encryption import encrypt_payload

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY")

VALID_MODELS = {
    "mistral-7b": "mistralai/mistral-7b-instruct-v0.3",
    "mistral-nemo": "mistralai/mistral-nemo",
    "llama-3-8b": "meta-llama/llama-3-8b-instruct",
    "llama-3.1-8b": "meta-llama/llama-3.1-8b-instruct",
    "llama-3-70b": "meta-llama/llama-3-70b-instruct",
}

def resolve_model(model: str) -> str:
    return VALID_MODELS.get(model, model)

def is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return exc.response.status_code in (429, 500, 502, 503, 504)
    return isinstance(exc, (requests.Timeout, requests.ConnectionError))

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception(is_retryable_error),
    reraise=True
)
def query_openrouter(
    prompt: str,
    model: str = "meta-llama/llama-3.1-8b-instruct",
    api_key: Optional[str] = None,
    max_tokens: int = 1024
) -> Dict[str, Any]:
    api_key = api_key or OPENROUTER_API_KEY
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY not set")

    model = resolve_model(model)
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt must be a non-empty string")

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens
    }

    logger.info(f"Querying {model}")
    resp = requests.post(
        OPENROUTER_API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.getenv("APP_URL", "http://localhost"),
            "X-Title": os.getenv("APP_TITLE", "secure-llm-client")
        },
        json=payload,
        timeout=30,
    )

    if resp.status_code == 400:
        logger.error(f"OpenRouter 400: {resp.text}")
    resp.raise_for_status()
    data = resp.json()
    if "choices" not in data:
        raise ValueError(f"Unexpected response: {data}")
    return data

def prepare_secure_query(
    data: Dict[str, Any],
    model: str = "llama-3.1-8b",
    encrypt_locally: bool = False
) -> Dict[str, Any]:
    if not data or "prompt" not in data:
        raise ValueError("Missing 'prompt' field")

    prompt = str(data["prompt"])
    encrypted_copy = None
    if encrypt_locally:
        enc = encrypt_payload(json.dumps({
            "prompt": prompt,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }))
        encrypted_copy = base64.b64encode(enc).decode() if isinstance(enc, bytes) else enc

    response = query_openrouter(prompt, model=model)
    return {
        "status": "success",
        "model": resolve_model(model),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "llm_response": response["choices"][0]["message"]["content"],
        "local_encrypted_audit": encrypted_copy
    }

if __name__ == "__main__":
    # This block should NOT run on Fly boot - only when you run manually
    result = prepare_secure_query(
        {"prompt": "Explain the TGDK vector fix for odd-length vectors"},
        model="llama-3.1-8b",
        encrypt_locally=True
    )
    print(json.dumps(result, indent=2)[:2000])
