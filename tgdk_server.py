"""
tgdk_server.py - TGDK.io Gateway FREE MODE (No Stripe, No GPU required)
Works with $0: superuser code gives unlimited tokens, front stays live.
When Stripe + RunPod are ready, just set env vars - no code change needed.
"""
import os, re, secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List
from fastapi import FastAPI, Header, HTTPException, Depends
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import aiosqlite
import httpx

# Stripe is OPTIONAL - free mode if not set
try:
    import stripe
    STRIPE_SECRET_KEY=os.getenv("STRIPE_SECRET_KEY","")
    if STRIPE_SECRET_KEY:
        stripe.api_key=STRIPE_SECRET_KEY
    STRIPE_AVAILABLE = bool(STRIPE_SECRET_KEY)
except:
    stripe = None
    STRIPE_SECRET_KEY=""
    STRIPE_AVAILABLE=False

SUPERUSER_CODE=os.getenv("SUPERUSER_CODE","BFE-TGDK-022ST")
DB_PATH=os.getenv("DB_PATH","./tgdk.db")
RUNPOD_POD_URL=os.getenv("RUNPOD_POD_URL","").rstrip("/") or os.getenv("GPU_BACKEND","").rstrip("/")
RUNPOD_ENDPOINT_ID=os.getenv("RUNPOD_ENDPOINT_ID","")
RUNPOD_API_KEY=os.getenv("RUNPOD_API_KEY","")

app=FastAPI(title="OliviaAI BFM Gateway - TGDK.io", version="4.0-free-mode")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS users (api_key TEXT PRIMARY KEY, email TEXT NOT NULL, tokens INTEGER DEFAULT 1000, superuser BOOLEAN DEFAULT 0, created_at TEXT NOT NULL)")
        await db.execute("CREATE TABLE IF NOT EXISTS usage (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, api_key TEXT NOT NULL, prompt_tokens INTEGER DEFAULT 0, completion_tokens INTEGER DEFAULT 0, total_tokens INTEGER DEFAULT 0, model TEXT DEFAULT 'olivia-bfm-large', endpoint TEXT DEFAULT '/v1/chat/completions')")
        await db.commit()
        async with db.execute("SELECT 1 FROM users WHERE api_key=?", (SUPERUSER_CODE,)) as cur:
            row=await cur.fetchone()
        if not row:
            await db.execute("INSERT INTO users (api_key, email, tokens, superuser, created_at) VALUES (?,?,?,?,?)", (SUPERUSER_CODE, "superuser@tgdk.io", 999999, 1, datetime.now(timezone.utc).isoformat()))
            await db.commit()

@app.on_event("startup")
async def on_startup():
    await init_db()
    print(f"[BFM] FREE MODE - Stripe: {STRIPE_AVAILABLE} | GPU: {'serverless '+RUNPOD_ENDPOINT_ID if RUNPOD_ENDPOINT_ID else ('pod '+RUNPOD_POD_URL if RUNPOD_POD_URL else 'mock (no GPU - site still live)')}")

def estimate_tokens(t): return max(1,len(t)//4)

async def get_user_by_key(api_key):
    if api_key==SUPERUSER_CODE:
        return {"api_key":api_key,"email":"superuser@tgdk.io","tokens":999999,"superuser":1}
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory=aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE api_key=?", (api_key,)) as cur:
            r=await cur.fetchone()
            return dict(r) if r else None

async def require_api_key(x_api_key: Optional[str]=Header(None), authorization: Optional[str]=Header(None)):
    key=x_api_key.strip() if x_api_key else (authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else None)
    if not key:
        raise HTTPException(401,"Missing X-API-Key - use BFE-TGDK-022ST for free testing")
    u=await get_user_by_key(key)
    if not u:
        raise HTTPException(401,"Invalid API key - try BFE-TGDK-022ST")
    return u

class GenerateKeyReq(BaseModel): email: str
class ChatMessage(BaseModel): role: str; content: str
class ChatReq(BaseModel): model: str="olivia-bfm-large"; messages: List[ChatMessage]; temperature: float=0.7; max_tokens: int=512

@app.get("/health")
@app.get("/api/health")
async def health():
    mode="free-mock"
    if RUNPOD_ENDPOINT_ID and RUNPOD_API_KEY:
        mode="serverless"
    elif RUNPOD_POD_URL:
        mode="pod"
    return {
        "status":"ok",
        "version":"4.0-free-mode",
        "mode":mode,
        "stripe_enabled": STRIPE_AVAILABLE,
        "message": "Free mode active - use superuser code BFE-TGDK-022ST for unlimited" if not STRIPE_AVAILABLE else "Stripe enabled",
        "gpu": {"endpoint_id": RUNPOD_ENDPOINT_ID} if RUNPOD_ENDPOINT_ID else ({"url": RUNPOD_POD_URL} if RUNPOD_POD_URL else {"status":"mock - no GPU cost, site live"}),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

@app.post("/api/auth/generate-key")
async def generate_key(req: GenerateKeyReq):
    if not re.match(r"[^@]+@[^@]+\.[^@]+", req.email):
        raise HTTPException(400,"Invalid email")
    new_key=f"tgdk_live_{secrets.token_urlsafe(32)}"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO users (api_key, email, tokens, created_at) VALUES (?,?,?,?)", (new_key, req.email.lower(), 1000, datetime.now(timezone.utc).isoformat()))
        await db.commit()
    return {"api_key":new_key,"email":req.email,"tokens":1000,"note":"Free 1000 tokens - no Stripe needed yet"}

@app.post("/v1/chat/completions")
async def chat(req: ChatReq, user=Depends(require_api_key)):
    last_msg = req.messages[-1].content if req.messages else ""
    prompt_tokens=sum(estimate_tokens(m.content) for m in req.messages)

    # FREE MODE: if no GPU configured, return live mock so tgdk.io works
    if not (RUNPOD_ENDPOINT_ID and RUNPOD_API_KEY) and not RUNPOD_POD_URL:
        mock = f"OliviaAI BFM [FREE MODE - TGDK.io is LIVE!]\n\nYou said: '{last_msg[:300]}'\n\nThis is running in free mode while we wait for bank/Stripe.\nYour superuser key BFE-TGDK-022ST has unlimited tokens.\n\nOnce you add $10 to RunPod + set RUNPOD_ENDPOINT_ID, I'll use the real large model + your modular RAG (quantum_sdk_toolkit.py, OliviaAI-SO, etc).\n\nFor now, site is up - no cost."
        comp=estimate_tokens(mock)
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT INTO usage (timestamp, api_key, prompt_tokens, completion_tokens, total_tokens, model, endpoint) VALUES (?,?,?,?,?,?,?)", (datetime.now(timezone.utc).isoformat(), user["api_key"], prompt_tokens, comp, prompt_tokens+comp, req.model, "/v1/chat/completions"))
            await db.commit()
        return {"id":"chatcmpl-free","object":"chat.completion","model":req.model+"-free","choices":[{"message":{"role":"assistant","content":mock},"finish_reason":"stop","index":0}],"usage":{"prompt_tokens":prompt_tokens,"completion_tokens":comp,"total_tokens":prompt_tokens+comp}}

    # Real GPU path (when you have funds)
    try:
        if RUNPOD_ENDPOINT_ID and RUNPOD_API_KEY:
            url=f"https://api.runpod.ai/v2/{RUNPOD_ENDPOINT_ID}/runsync"
            headers={"Authorization":f"Bearer {RUNPOD_API_KEY}","Content-Type":"application/json"}
            payload={"input":{"messages":[m.dict() for m in req.messages],"temperature":req.temperature,"max_tokens":req.max_tokens}}
            async with httpx.AsyncClient(timeout=120) as c:
                r=await c.post(url,json=payload,headers=headers)
                r.raise_for_status()
                data=r.json()
                out=data.get("output",data)
        else:
            url=f"{RUNPOD_POD_URL}/v1/chat/completions"
            async with httpx.AsyncClient(timeout=120) as c:
                r=await c.post(url,json={"model":req.model,"messages":[m.dict() for m in req.messages],"temperature":req.temperature,"max_tokens":req.max_tokens})
                r.raise_for_status()
                out=r.json()
    except Exception as e:
        raise HTTPException(500,f"GPU error (but site stays live): {e}")

    text=out["choices"][0]["message"]["content"] if "choices" in out else str(out)
    comp=estimate_tokens(text)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO usage (timestamp, api_key, prompt_tokens, completion_tokens, total_tokens, model, endpoint) VALUES (?,?,?,?,?,?,?)", (datetime.now(timezone.utc).isoformat(), user["api_key"], prompt_tokens, comp, prompt_tokens+comp, req.model, "/v1/chat/completions"))
        await db.commit()
    return {"id":"chatcmpl-bfm-large","object":"chat.completion","model":req.model,"choices":[{"message":{"role":"assistant","content":text},"finish_reason":"stop","index":0}],"usage":{"prompt_tokens":prompt_tokens,"completion_tokens":comp,"total_tokens":prompt_tokens+comp}}
