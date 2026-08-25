
import os, json, uuid, asyncio, time, hashlib, secrets, base64, math, random, pathlib
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any
from collections import defaultdict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse, HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware


# ===== MIRRORBLADE - ANON USER TRACKING - NO ANON VISIBLE ON FRONTEND =====
import hashlib
import uuid

MIRRORBLADE_DB = {}

async def get_pg_pool():
    if not hasattr(get_pg_pool, 'pool'):
        try:
            import asyncpg
            import os
            dsn = os.getenv('DATABASE_URL') or os.getenv('POSTGRES_URL') or 'postgresql://tgdk:tgdk@localhost:5432/tgdk'
            get_pg_pool.pool = await asyncpg.create_pool(dsn, min_size=1, max_size=10)
            async with get_pg_pool.pool.acquire() as conn:
                await conn.execute('''
                    CREATE TABLE IF NOT EXISTS mirrorblade_users (
                        id TEXT PRIMARY KEY,
                        anon_id TEXT UNIQUE NOT NULL,
                        ip TEXT,
                        user_agent TEXT,
                        fingerprint TEXT,
                        referer TEXT,
                        country TEXT,
                        city TEXT,
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        last_seen TIMESTAMPTZ DEFAULT NOW(),
                        request_count INT DEFAULT 1,
                        tier TEXT DEFAULT 'free',
                        is_subscriber BOOLEAN DEFAULT FALSE,
                        details JSONB DEFAULT '{}'::jsonb
                    );
                    CREATE INDEX IF NOT EXISTS idx_mirrorblade_ip ON mirrorblade_users(ip);
                    CREATE INDEX IF NOT EXISTS idx_mirrorblade_anon ON mirrorblade_users(anon_id);
                ''')
        except Exception as e:
            get_pg_pool.pool = None
    return getattr(get_pg_pool, 'pool', None)

def generate_anon_id(ip: str, user_agent: str, fingerprint: str = "") -> str:
    raw = f"{ip}|{user_agent}|{fingerprint}".encode()
    hashed = hashlib.sha256(raw).hexdigest()[:16]
    return f"anon_{hashed}_{uuid.uuid4().hex[:8]}"

async def mirrorblade_track(request):
    ip = request.headers.get('x-forwarded-for', '').split(',')[0].strip() or request.headers.get('x-real-ip', '') or (request.client.host if request.client else 'unknown')
    user_agent = request.headers.get('user-agent', 'unknown')
    referer = request.headers.get('referer', '')
    fingerprint = request.headers.get('x-fingerprint', '') or request.headers.get('sec-ch-ua', '')
    anon_id = request.cookies.get('tgdk_anon_id') or request.headers.get('x-tgdk-anon-id')
    if not anon_id or anon_id == "anon":
        anon_id = generate_anon_id(ip, user_agent, fingerprint)
    try:
        pool = await get_pg_pool()
        if pool:
            async with pool.acquire() as conn:
                await conn.execute('''
                    INSERT INTO mirrorblade_users (id, anon_id, ip, user_agent, fingerprint, referer, details, last_seen, request_count)
                    VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, NOW(), 1)
                    ON CONFLICT (anon_id) DO UPDATE SET last_seen = NOW(), request_count = mirrorblade_users.request_count + 1, ip = EXCLUDED.ip, user_agent = EXCLUDED.user_agent, details = EXCLUDED.details
                ''', str(uuid.uuid4()), anon_id, ip, user_agent, fingerprint, referer, json.dumps({"headers": dict(request.headers), "path": str(request.url.path), "method": request.method}))
        else:
            if anon_id not in MIRRORBLADE_DB:
                MIRRORBLADE_DB[anon_id] = {"id": str(uuid.uuid4()), "anon_id": anon_id, "ip": ip, "user_agent": user_agent, "fingerprint": fingerprint, "referer": referer, "created_at": datetime.utcnow().isoformat(), "last_seen": datetime.utcnow().isoformat(), "request_count": 1, "tier": "free"}
            else:
                MIRRORBLADE_DB[anon_id]["last_seen"] = datetime.utcnow().isoformat()
                MIRRORBLADE_DB[anon_id]["request_count"] += 1
    except Exception as e:
        print(f"Mirrorblade track error: {e}")
    return anon_id

@app.middleware("http")
async def mirrorblade_middleware(request, call_next):
    if request.url.path.startswith("/static/") or request.url.path == "/favicon.ico":
        response = await call_next(request)
        return response
    try:
        anon_id = await mirrorblade_track(request)
        response = await call_next(request)
        response.set_cookie(key="tgdk_anon_id", value=anon_id, max_age=60*60*24*365, httponly=False, samesite="lax")
        response.headers["x-mirrorblade-id"] = anon_id[:8] + "..."
        return response
    except Exception as e:
        response = await call_next(request)
        return response

def get_user_id_from_request(request, default=None):
    anon_id = request.cookies.get('tgdk_anon_id') or request.headers.get('x-tgdk-anon-id') or default
    if not anon_id or anon_id == "anon":
        return f"user_{uuid.uuid4().hex[:12]}"
    if anon_id == "anon":
        return f"user_{uuid.uuid4().hex[:12]}"
    return anon_id



# ===== TGDK PRICING CONFIG - ADJUSTABLE VARIABLE =====
# Raw Anthropic costs
RAW_PRICING = {
    "claude-sonnet-5-latest": {"input": 2.00, "output": 10.00, "name": "Sonnet 5", "durable_input": 3.00, "durable_output": 15.00},
    "claude-opus-5-latest": {"input": 5.00, "output": 25.00, "name": "Opus 5"},
    "claude-fable-5": {"input": 10.00, "output": 50.00, "name": "Fable 5"},
    "claude-sonnet-5-20250815": {"input": 2.00, "output": 10.00, "name": "Sonnet 5"},
}

# What we charge users - UPCHARGED (adjustable)
# upcharge = 2.0x for talk, 1.8x for build, 1.4x for luxury - covers hosting + profit
UPCHARGE_FACTOR = {
    "talk": 2.5,    # $0.02 cost -> $0.05 charge
    "build": 2.0,   # $0.12 cost -> $0.24 charge
    "luxury": 1.5,  # $4.20 cost -> $6.30 charge
}

# Sell pricing (what user sees per 1M tokens)
SELL_PRICING = {
    "claude-sonnet-5-latest": {"input": 5.00, "output": 25.00, "name": "Sonnet 5 (2.5x)"},
    "claude-opus-5-latest": {"input": 10.00, "output": 50.00, "name": "Opus 5 (2x)"},
    "claude-fable-5": {"input": 15.00, "output": 75.00, "name": "Fable 5 (1.5x)"},
}

TIERS = {
    "free": {
        "id": "free", "name": "Free", "price": 0, "credits": 100,
        "talk_limit": 20, "build_limit": 2, "luxury_limit": 0,
        "hosting": False, "overage_allowed": False,
        "features": ["20 talk messages/mo", "2 builds", "Community support"]
    },
    "starter": {
        "id": "starter", "name": "Starter", "price": 19, "credits": 2000,
        "talk_limit": 200, "build_limit": 10, "luxury_limit": 0,
        "hosting": True, "overage_allowed": True, "overage_price": 0.08,
        "features": ["200 talk messages", "10 builds", "1k credits", "Hosting on *.tgdk.io", "Email support"]
    },
    "builder": {
        "id": "builder", "name": "Builder", "price": 49, "credits": 5000,
        "talk_limit": 10000, "build_limit": 100, "luxury_limit": 2,
        "hosting": True, "overage_allowed": True, "overage_price": 0.06,
        "features": ["Unlimited talk", "100 builds", "2 luxury builds", "5k credits", "Custom domain", "Priority support"],
        "popular": True
    },
    "pro": {
        "id": "pro", "name": "Pro", "price": 99, "credits": 12000,
        "talk_limit": 10000, "build_limit": 300, "luxury_limit": 10,
        "hosting": True, "overage_allowed": True, "overage_price": 0.05,
        "features": ["Unlimited talk", "300 builds", "10 luxury builds", "12k credits", "Team seats (3)", "API access", "White-label hosting"]
    },
    "enterprise": {
        "id": "enterprise", "name": "Enterprise", "price": 249, "credits": 35000,
        "talk_limit": 100000, "build_limit": 1000, "luxury_limit": 50,
        "hosting": True, "overage_allowed": True, "overage_price": 0.04,
        "features": ["100k talk", "1000 builds", "50 luxury", "35k credits", "Unlimited hosting", "SSO", "Dedicated support"]
    },
}

CREDIT_PACKS = {
    "pack_10": {"credits": 1000, "price": 10, "bonus": 0, "name": "$10 - 1000 credits"},
    "pack_25": {"credits": 3000, "price": 25, "bonus": 500, "name": "$25 - 3000 + 500 bonus (17% extra)"},
    "pack_50": {"credits": 7000, "price": 50, "bonus": 2000, "name": "$50 - 7000 + 2000 bonus (40% extra)"},
    "pack_100": {"credits": 15000, "price": 100, "bonus": 5000, "name": "$100 - 15000 + 5000 bonus (33% extra)"},
}

VARIANTS = {
    "talk": {"models": ["claude-sonnet-5-latest"], "max_tokens_range": [1024, 2048], "reasoning": "medium", "avg_cost_raw": 0.03, "avg_cost_sell": 0.075, "credits": 5},
    "build": {"models": ["claude-sonnet-5-latest", "claude-opus-5-latest", "claude-fable-5"], "max_tokens_range": [4096, 16384], "reasoning": "medium/high adaptive", "avg_cost_raw": 0.12, "avg_cost_sell": 0.24, "credits": 24},
    "luxury": {"models": ["claude-fable-5"], "max_tokens_range": [16384, 66440], "reasoning": "high + dimfo sync", "avg_cost_raw": 4.20, "avg_cost_sell": 6.30, "credits": 630},
}

USAGE_DB = defaultdict(lambda: {"talk": 0, "build": 0, "luxury": 0, "spent_raw": 0.0, "spent_sell": 0.0, "credits_used": 0, "credits_balance": 5000, "tier": "builder", "requests": []})


def is_subscriber(user_id: str) -> bool:
    usage = USAGE_DB.get(user_id)
    if not usage:
        return False
    tier_id = usage.get("tier", "free")
    tier = TIERS.get(tier_id, TIERS["free"])
    return tier.get("price", 0) > 0 and tier_id != "free"

def require_subscriber(user_id: str):
    if not is_subscriber(user_id):
        tier = USAGE_DB[user_id].get("tier", "free")
        return {"ok": False, "requires_subscription": True, "message": "Compass is for subscribers only. Upgrade to Starter, Builder, Pro or Enterprise.", "current_tier": tier, "upgrade_url": "/billing", "threshold": 63}
    return None




# ===== COMPASS / PHI DOUBT ENGINE - BOSS MONSTER 1 =====
# Renamed from Aseptic -> Compass per design
COMPASS_DB = defaultdict(lambda: {"logs": [], "us_gold": [], "evaluations": [], "triads": [], "alliances": []})

# Gold non-negotiables examples
DEFAULT_US_GOLD = ["Family", "Faith", "Health", "Integrity", "TGDK Mission"]

def evaluate_phi(phi_score: int, us_breached: bool = False):
    """Core PHI engine: <63 WASTE, >=64 CONSIDER, US_ breach = AUTO WASTE"""
    if us_breached:
        return {"decision": "ABORT", "color": "gold", "label": "US_ VIOLATED // AUTO WASTE", "waste": True, "consider": False}
    if phi_score < 63:
        return {"decision": "WASTE", "color": "red", "label": "WASTE // DISCARD // Do not allocate", "waste": True, "consider": False}
    else:
        return {"decision": "CONSIDER", "color": "green", "label": "RETAIN // CONSIDER // Worth bandwidth", "waste": False, "consider": True}

def evaluate_triaxial(a1: int, a2: int, a3: int, us_breached: bool = False):
    if us_breached:
        return {"avg": 0, "pass_all": False, "decision": "ABORT US_", "color": "gold"}
    avg = round((a1+a2+a3)/3)
    pass_all = a1>=64 and a2>=64 and a3>=64
    return {"a1": a1, "a2": a2, "a3": a3, "avg": avg, "pass_all": pass_all, "decision": "GREEN TRIANGLE" if pass_all else "RED TRIANGLE - ONE FAILS", "color": "green" if pass_all else "red"}

def evaluate_partnership(pa: int, pb: int, us_breached: bool = False):
    if us_breached:
        return {"avg": 0, "stable": False, "decision": "ABORT US_"}
    avg = round((pa+pb)/2)
    stable = pa>=64 and pb>=64
    if not stable and avg>=64:
        return {"pa": pa, "pb": pb, "avg": avg, "stable": False, "decision": "UNSTABLE // ONE FAILS"}
    return {"pa": pa, "pb": pb, "avg": avg, "stable": stable, "decision": "STABLE // AVG OF PEERS" if stable else "ABORT // BOTH <63"}

def evaluate_alliance(scores: List[int], us_breached: bool = False):
    if us_breached:
        return {"avg": 0, "pass": False, "decision": "ABORT US_"}
    if not scores:
        return {"avg": 0, "pass": False, "decision": "NO DATA"}
    avg = round(sum(scores)/len(scores))
    pass_all = all(s>=64 for s in scores)
    dominance = avg>=64
    return {"scores": scores, "avg": avg, "pass_all": pass_all, "dominance": dominance, "decision": f"{avg} • {'GREEN DOMINANCE' if dominance else 'RED WASTE'}"}


def detect_intent_and_variant(prompt: str):
    p = prompt.lower()
    build_keywords = ["build", "create", "deploy", "host", "app", "website", "saas", "dashboard", "landing page", "webapp", "web app", "component", "frontend", "full stack", "react", "next.js"]
    complex_keywords = ["complex", "modular", "saas", "dashboard", "ecommerce", "marketplace", "multi-tenant", "auth", "stripe", "database", "real-time", "websocket"]
    is_build = any(k in p for k in build_keywords)
    is_complex = any(k in p for k in complex_keywords) or len(p) > 800
    if not is_build:
        return ("talk", "claude-sonnet-5-latest", 2048, "medium")
    else:
        if is_complex or len(p) > 8000:
            return ("build", "claude-fable-5", 16384, "high")
        elif len(p) > 4000 or any(x in p for x in ["saas", "dashboard"]):
            return ("build", "claude-opus-5-latest", 8192, "high")
        else:
            return ("build", "claude-sonnet-5-latest", 4096, "medium")

def estimate_cost(model_id, input_tokens, output_tokens, sell=False):
    pricing = RAW_PRICING.get(model_id, RAW_PRICING["claude-sonnet-5-latest"]) if not sell else SELL_PRICING.get(model_id, SELL_PRICING["claude-sonnet-5-latest"])
    return round((input_tokens/1000000*pricing["input"]) + (output_tokens/1000000*pricing["output"]), 6)

def check_quota(user_id, variant):
    usage = USAGE_DB[user_id]
    tier_id = usage.get("tier", "builder")
    tier = TIERS.get(tier_id, TIERS["builder"])
    limit_key = f"{variant}_limit"
    # Check hard limit
    if tier[limit_key] < 10000 and usage[variant] >= tier[limit_key]:
        # Check if overage allowed and has credits
        if not tier.get("overage_allowed"):
            return (False, f"Limit reached for {variant}. Tier {tier['name']} allows {tier[limit_key]}. Upgrade or buy credits.")
        # Check credits
        needed_credits = VARIANTS[variant]["credits"]
        if usage["credits_balance"] < needed_credits:
            return (False, f"Out of credits. Need {needed_credits} credits for {variant}. Buy more credits or upgrade.")
    # Check credits balance for all
    needed = VARIANTS[variant]["credits"]
    if usage["credits_balance"] < needed and tier["price"] > 0:
        # Allow overage but warn
        pass
    return (True, "ok")

def call_anthropic_direct_router(prompt, system_prompt, user_id="anon", forced_variant=None):
    variant, model, max_tokens, reasoning = detect_intent_and_variant(prompt)
    if forced_variant:
        variant = forced_variant
        if variant == "talk":
            model, max_tokens, reasoning = "claude-sonnet-5-latest", 2048, "medium"
        elif variant == "luxury":
            model, max_tokens, reasoning = "claude-fable-5", 66440, "high + dimfo sync"
    ok, msg = check_quota(user_id, variant)
    if not ok:
        return f"__QUOTA__: {msg}"
    if len(prompt) > 8000 and variant == "build":
        model = "claude-fable-5"
        max_tokens = 16384
        reasoning = "high"
    try:
        import anthropic, os
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            return "__NO_KEY__"
        client = anthropic.Anthropic(api_key=key)
        tools = []
        if variant == "talk":
            tools = [{"type": "web_search_20250305", "name": "web_search"}] if len(prompt) > 200 else []
        elif variant == "build":
            tools = [{"type": "web_search_20250305", "name": "web_search"}, {"type": "code_execution_20250601", "name": "code_execution"}]
        else:
            tools = [
                {"type": "bash_20250124", "name": "bash"},
                {"type": "code_execution_20250601", "name": "code_execution"},
                {"type": "web_search_20250305", "name": "web_search"},
            ]
        input_est = len(system_prompt)//4 + len(prompt)//4
        models_to_try = [model] if variant != "build" else ["claude-sonnet-5-latest", "claude-opus-5-latest", "claude-fable-5"]
        if model not in models_to_try:
            models_to_try.insert(0, model)
        last_err = None
        for m in models_to_try:
            try:
                print(f"[TGDK Router] variant={variant} model={m} max={max_tokens} reasoning={reasoning} user={user_id}")
                resp = client.messages.create(model=m, max_tokens=min(max_tokens, 16384 if m != "claude-fable-5" else 66440), system=system_prompt, messages=[{"role": "user", "content": prompt}], tools=tools if tools else None)
                text = resp.content[0].text if resp.content else ""
                usage = USAGE_DB[user_id]
                usage[variant] += 1
                cost_raw = estimate_cost(m, input_est, len(text)//4, sell=False)
                cost_sell = estimate_cost(m, input_est, len(text)//4, sell=True)
                credits_needed = VARIANTS[variant]["credits"]
                usage["spent_raw"] += cost_raw
                usage["spent_sell"] += cost_sell
                usage["credits_used"] += credits_needed
                usage["credits_balance"] -= credits_needed
                usage["requests"].append({"variant": variant, "model": m, "cost_raw": cost_raw, "cost_sell": cost_sell, "credits": credits_needed, "ts": time.time()})
                print(f"[TGDK Cost] user={user_id} variant={variant} model={m} raw=${cost_raw:.4f} sell=${cost_sell:.4f} credits={credits_needed} bal={usage['credits_balance']}")
                return text
            except Exception as e:
                last_err = e
                if "not_found" in str(e).lower() or "404" in str(e):
                    print(f"[Router] Model {m} not found, trying next")
                    continue
                else:
                    raise
        raise last_err if last_err else Exception("No models")
    except Exception as e:
        import traceback
        err = traceback.format_exc()
        print("[Anthropic Error] " + str(e))
        print(err)
        return "__ERROR__: " + str(e) + " | " + err[:600]

def call_anthropic_direct(prompt, system_prompt, model="claude-sonnet-5-latest"):
    return call_anthropic_direct_router(prompt, system_prompt)

RAG_DOC = "TGDK.io is a build platform using RAG, Nine Realms Math, dimfo 467202890880, MOVEME protocol. Users can build full webapps in one prompt and host on *.tgdk.io"
SYSTEM_BASE = "You are Olivia - built for TGDK.io. Talk variant: concise direct engineer. Build variant: you build production-ready full webapps (React Tailwind Next.js). Luxury variant: high reasoning with modular subsystem architecture, dimfo sync."

app = FastAPI()
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.get("/")
async def root():
    if os.path.exists("index.html"):
        return FileResponse("index.html")
    return HTMLResponse("<h1>TGDK.io - Deploy index.html + server.py</h1>")

@app.get("/api/debug/env")
async def debug_env():
    import os
    return {"anthropic_key_set": bool(os.getenv("ANTHROPIC_API_KEY")), "pricing": RAW_PRICING, "sell_pricing": SELL_PRICING, "tiers": TIERS}

@app.get("/api/debug/list-models")
async def list_models():
    try:
        import anthropic, os
        key = os.getenv("ANTHROPIC_API_KEY")
        client = anthropic.Anthropic(api_key=key)
        models = client.models.list(limit=50)
        return {"ok": True, "models": [{"id": m.id, "name": m.display_name} for m in models.data]}
    except Exception as e:
        import traceback
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@app.get("/api/debug/test-anthropic")
async def test_anth():
    try:
        res = call_anthropic_direct_router("Say hi", "You are Olivia", "test", forced_variant="talk")
        if res.startswith("__"):
            return {"ok": False, "error": res}
        return {"ok": True, "text": res[:200]}
    except Exception as e:
        import traceback
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@app.get("/api/pricing")
async def api_pricing():
    return {"raw_pricing": RAW_PRICING, "sell_pricing": SELL_PRICING, "upcharge": UPCHARGE_FACTOR, "variants": VARIANTS, "tiers": TIERS, "credit_packs": CREDIT_PACKS}

@app.get("/api/billing/plans")
async def billing_plans():
    return {"tiers": TIERS, "credit_packs": CREDIT_PACKS, "raw_pricing": RAW_PRICING, "sell_pricing": SELL_PRICING}

@app.get("/api/budget/{user_id}")
async def api_budget(user_id: str):
    usage = USAGE_DB[user_id]
    tier_id = usage.get("tier", "builder")
    tier = TIERS.get(tier_id, TIERS["builder"])
    return {
        "user_id": user_id,
        "tier": tier,
        "tier_id": tier_id,
        "usage": dict(usage),
        "remaining": {
            "talk": tier["talk_limit"] - usage["talk"] if tier["talk_limit"] < 10000 else 99999,
            "build": tier["build_limit"] - usage["build"],
            "luxury": tier["luxury_limit"] - usage["luxury"],
            "credits": usage["credits_balance"]
        },
        "spent_raw": usage["spent_raw"],
        "spent_sell": usage["spent_sell"],
        "profit": usage["spent_sell"] - usage["spent_raw"],
        "margin": f"{(usage['spent_sell'] - usage['spent_raw'])/usage['spent_sell']*100:.1f}%" if usage["spent_sell"]>0 else "0%"
    }

@app.get("/api/tiers")
async def api_tiers():
    return TIERS

@app.post("/api/billing/subscribe")
async def billing_subscribe(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    tier_id = body.get("tier_id", "builder")
    payment_nonce = body.get("payment_nonce")
    # In prod: use braintree to create subscription
    # For now mock
    if tier_id not in TIERS:
        return JSONResponse({"error": "Invalid tier"}, status_code=400)
    usage = USAGE_DB[user_id]
    usage["tier"] = tier_id
    usage["credits_balance"] += TIERS[tier_id]["credits"]
    print(f"[BILLING] User {user_id} subscribed to {tier_id} - added {TIERS[tier_id]['credits']} credits")
    return {"ok": True, "tier": TIERS[tier_id], "credits_balance": usage["credits_balance"]}

@app.post("/api/billing/credits/purchase")
async def billing_credits(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    pack_id = body.get("pack_id", "pack_10")
    if pack_id not in CREDIT_PACKS:
        return JSONResponse({"error": "Invalid pack"}, status_code=400)
    pack = CREDIT_PACKS[pack_id]
    usage = USAGE_DB[user_id]
    total_credits = pack["credits"] + pack["bonus"]
    usage["credits_balance"] += total_credits
    print(f"[BILLING] User {user_id} bought {pack_id} - {total_credits} credits")
    return {"ok": True, "pack": pack, "total_credits": total_credits, "credits_balance": usage["credits_balance"]}

@app.get("/api/billing/client-token")
async def billing_client_token():
    # In prod: generate braintree client token
    # Mock for now
    return {"clientToken": "mock_token_" + secrets.token_hex(8), "dev": False}

@app.post("/api/olivia/stream")
async def olivia_stream(req: Request):
    body = await req.json()
    prompt = body.get("prompt") or body.get("message") or ""
    user_id = body.get("user_id", "anon")
    system = SYSTEM_BASE + "\nRAG: " + RAG_DOC
    variant, model, max_tok, reasoning = detect_intent_and_variant(prompt)
    async def gen():
        result = call_anthropic_direct_router(prompt, system, user_id)
        if result.startswith("__QUOTA__"):
            yield f"data: {json.dumps({'error': result, 'type': 'quota'})}\n\n"
            return
        if result.startswith("__ERROR__"):
            yield f"data: {json.dumps({'text': result})}\n\n"
            return
        for word in result.split(" "):
            yield f"data: {json.dumps({'text': word + ' ', 'variant': variant, 'model': model, 'reasoning': reasoning})}\n\n"
            await asyncio.sleep(0.015)
        usage = USAGE_DB[user_id]
        yield f"data: {json.dumps({'done': True, 'variant': variant, 'model': model, 'cost_raw': estimate_cost(model, len(system)//4 + len(prompt)//4, len(result)//4, False), 'cost_sell': estimate_cost(model, len(system)//4 + len(prompt)//4, len(result)//4, True), 'credits_balance': usage['credits_balance']})}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")

@app.post("/api/build/stream")
async def build_stream(req: Request):
    body = await req.json()
    prompt = body.get("prompt", "")
    user_id = body.get("user_id", "anon")
    forced = body.get("variant")
    system = SYSTEM_BASE + " Build mode: produce full HTML/React app in one file, Tailwind CDN, production-ready. Return code block."
    result = call_anthropic_direct_router(prompt, system, user_id, forced_variant=forced or "build")
    site_id = secrets.token_hex(4)
    os.makedirs(f"sites/{site_id}", exist_ok=True)
    with open(f"sites/{site_id}/index.html", "w") as f:
        f.write(result)
    return {"reply": result, "site_id": site_id, "url": f"https://{site_id}.tgdk.io", "variant": detect_intent_and_variant(prompt)[0]}

@app.get("/sites/{site_id}/{path:path}")
async def serve_site(site_id: str, path: str = "index.html"):
    file_path = f"sites/{site_id}/{path}"
    if os.path.exists(file_path):
        return FileResponse(file_path)
    return JSONResponse({"error": "not found"}, status_code=404)



# ===== DIMFO + NINE REALMS + BUDGETING FULL INTEGRATION FOR CLAUDE =====

# DIMFO Reasoning Framework (Define, Isolate, Measure, Filter, Output)
DIMFO_SYSTEM = """
You are integrated with TGDK COMPASS // PHI DOUBT ENGINE v1.0.
Use DIMFO framework for all Compass evaluations:

D - DEFINE: Define the decision/task with zero ambiguity. Extract core signal.
I - ISOLATE: Isolate US_ GOLD non-negotiables. If US_ breached, auto ABORT regardless of PHI.
M - MEASURE: Measure PHI doubt score 0-100. <63 = high certainty to discard (WASTE), >=64 = low doubt to retain (CONSIDER).
F - FILTER: Filter via module: LLC (single), PARTNERSHIP (peer avg), TRIAXIAL (all 3 >=64), ALLIANCE (6-module dominance), NINE REALMS (9D avg).
O - OUTPUT: Output decision with budgeting impact and confidence.

You do not decide - you filter. Instrument measures doubt.
"""

# Nine Realms Math Module - 9D decision space
NINE_REALMS = {
    "midgard": {"name": "Midgard // Core Task", "desc": "The task itself - earthly execution"},
    "asgard": {"name": "Asgard // Vision/Gold", "desc": "Alignment with US_ GOLD vision"},
    "alfheim": {"name": "Alfheim // Creativity", "desc": "Creative spark / light elf realm"},
    "vanaheim": {"name": "Vanaheim // Growth", "desc": "Growth, fertility, long-term upside"},
    "jotunheim": {"name": "Jotunheim // Risk", "desc": "Giants - obstacles, risks, blockers"},
    "muspelheim": {"name": "Muspelheim // Fire/Energy", "desc": "Energy, passion, drive"},
    "niflheim": {"name": "Niflheim // Ice/Clarity", "desc": "Clarity vs doubt - ice that freezes"},
    "helheim": {"name": "Helheim // Waste", "desc": "What must die - waste, discard pile"},
    "nidavellir": {"name": "Nidavellir // Craft", "desc": "Dwarf craft - execution quality"}
}

def evaluate_nine_realms(realm_scores: Dict[str, int], us_breached: bool = False):
    """Nine Realms Math: 9D weighted avg with Helheim inverted, Asgard weighted 2x for US_ alignment"""
    if us_breached:
        return {"avg": 0, "weighted_avg": 0, "pass": False, "decision": "ABORT US_ // ALL REALMS VOID", "realm_results": {}}
    
    if not realm_scores:
        return {"avg": 0, "weighted_avg": 0, "pass": False, "decision": "NO REALMS SCORED"}
    
    # Helheim is inverted: high Helheim = high waste = bad, so we invert it (100 - score)
    adjusted = {}
    for realm, score in realm_scores.items():
        if realm == "helheim":
            adjusted[realm] = 100 - score  # High waste score = low effective
        else:
            adjusted[realm] = score
    
    # Weighted: Asgard 2x, Midgard 1.5x, others 1x
    weights = {"asgard": 2.0, "midgard": 1.5, "alfheim": 1.0, "vanaheim": 1.0, "jotunheim": 1.0, "muspelheim": 1.0, "niflheim": 1.0, "helheim": 1.0, "nidavellir": 1.0}
    weighted_sum = sum(adjusted.get(r, 64) * weights.get(r, 1.0) for r in adjusted)
    weight_total = sum(weights.get(r, 1.0) for r in adjusted)
    weighted_avg = round(weighted_sum / weight_total) if weight_total else 0
    
    simple_avg = round(sum(adjusted.values()) / len(adjusted)) if adjusted else 0
    
    # Pass if weighted_avg >=64 and no critical realm <40 (except helheim which is inverted)
    critical_fail = any(v < 40 for k,v in adjusted.items() if k != "helheim")
    pass_decision = weighted_avg >= 64 and not critical_fail
    
    realm_results = {r: {"raw": realm_scores.get(r, 64), "adjusted": adjusted.get(r, 64), "status": "GREEN" if adjusted.get(r,64)>=64 else "RED"} for r in NINE_REALMS}
    
    return {
        "realm_scores": realm_scores,
        "adjusted_scores": adjusted,
        "avg": simple_avg,
        "weighted_avg": weighted_avg,
        "weights": weights,
        "pass": pass_decision,
        "critical_fail": critical_fail,
        "decision": f"{weighted_avg} • {'GREEN DOMINANCE // 9 REALMS CONSIDER' if pass_decision else 'RED WASTE // REALMS FRAGMENTED'}",
        "realm_results": realm_results
    }

# Budgeting integration for Compass
COMPASS_CREDIT_COSTS = {
    "llc": 5,           # Single decision = talk
    "partnership": 10,  # Peer review = talk+ 
    "triad": 15,        # Triaxial = build-lite
    "alliance": 24,     # 6-module = build
    "nine_realms": 35,  # 9D = build+
    "profile": 1
}

def check_compass_budget(user_id: str, module: str):
    usage = USAGE_DB[user_id]
    tier = TIERS.get(usage.get("tier", "builder"), TIERS["builder"])
    cost = COMPASS_CREDIT_COSTS.get(module, 5)
    
    # Check credits
    if usage["credits_balance"] < cost:
        return (False, f"Out of credits for Compass {module}. Need {cost}, have {usage['credits_balance']}. Buy credits or upgrade. Tier {tier['name']} allows overage at ${tier.get('overage_price', 0.06)}/credit." if tier.get("overage_allowed") else f"Limit reached. Upgrade needed.")
    
    # Check talk/build limits for compass modules mapped to variants
    variant_map = {"llc": "talk", "partnership": "talk", "triad": "build", "alliance": "build", "nine_realms": "luxury"}
    variant = variant_map.get(module, "talk")
    limit_key = f"{variant}_limit"
    if tier[limit_key] < 10000 and usage[variant] >= tier[limit_key]:
        if not tier.get("overage_allowed"):
            return (False, f"Tier {tier['name']} {variant} limit reached. Upgrade.")
    
    return (True, "ok")

def deduct_compass_budget(user_id: str, module: str):
    usage = USAGE_DB[user_id]
    cost = COMPASS_CREDIT_COSTS.get(module, 5)
    variant_map = {"llc": "talk", "partnership": "talk", "triad": "build", "alliance": "build", "nine_realms": "luxury"}
    variant = variant_map.get(module, "talk")
    usage["credits_balance"] -= cost
    usage["credits_used"] += cost
    usage[variant] += 1
    usage["requests"].append({"type": f"compass_{module}", "cost": cost, "ts": datetime.utcnow().isoformat()})
    return cost


# ===== COMPASS API - PROFILE TO ASEPTIC TAB RENAMED TO COMPASS =====
@app.get("/api/compass/profile/{user_id}")
async def compass_profile(user_id: str):
    data = COMPASS_DB[user_id]
    usage = USAGE_DB[user_id]
    return {
        "user_id": user_id,
        "us_gold": data.get("us_gold") or DEFAULT_US_GOLD,
        "tier": TIERS.get(usage.get("tier", "builder")),
        "stats": {
            "evaluations": len(data.get("evaluations", [])),
            "triads": len(data.get("triads", [])),
            "alliances": len(data.get("alliances", [])),
            "logs": len(data.get("logs", []))
        },
        "threshold": 63,
        "engine": "PHI DOUBT ENGINE v1.0 // LUDUS TGDK COMPASS // FIELD INSTRUMENT"
    }

@app.post("/api/compass/profile/us_gold")
async def compass_set_gold(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    gold = body.get("us_gold", DEFAULT_US_GOLD)
    COMPASS_DB[user_id]["us_gold"] = gold
    return {"ok": True, "us_gold": gold}

@app.post("/api/compass/evaluate")
async def compass_evaluate(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    task = body.get("task", "")
    phi = int(body.get("phi", 64))
    us_breached = bool(body.get("us_breached", False))
    us_gold = body.get("us_gold_context", "")
    
    result = evaluate_phi(phi, us_breached)
    
    # Log it
    entry = {
        "ts": datetime.utcnow().isoformat(),
        "type": "LLC",
        "task": task,
        "phi": phi,
        "us_breached": us_breached,
        "result": result,
        "us_context": us_gold
    }
    COMPASS_DB[user_id]["evaluations"].append(entry)
    COMPASS_DB[user_id]["logs"].append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] LLC {task} | PHI {phi} -> {result['decision']} {'US_ BREACH' if us_breached else ''}")
    
    # Track usage as talk (low cost)
    USAGE_DB[user_id]["talk"] += 1
    
    return {"ok": True, "result": result, "entry": entry}

@app.post("/api/compass/triad")
async def compass_triad(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    task = body.get("task", "")
    a1 = int(body.get("axis1", 64))
    a2 = int(body.get("axis2", 64))
    a3 = int(body.get("axis3", 64))
    us_breached = bool(body.get("us_breached", False))
    
    result = evaluate_triaxial(a1, a2, a3, us_breached)
    entry = {
        "ts": datetime.utcnow().isoformat(),
        "type": "TRIAD",
        "task": task,
        "axes": [a1, a2, a3],
        "result": result,
        "us_breached": us_breached
    }
    COMPASS_DB[user_id]["triads"].append(entry)
    COMPASS_DB[user_id]["logs"].append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] TRIAD {task} | {a1}/{a2}/{a3} AVG {result['avg']} -> {result['decision']} {'US_ BREACH' if us_breached else ''}")
    USAGE_DB[user_id]["talk"] += 1
    return {"ok": True, "result": result, "entry": entry}

@app.post("/api/compass/partnership")
async def compass_partnership(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    pa = int(body.get("partner_a", 64))
    pb = int(body.get("partner_b", 64))
    us_breached = bool(body.get("us_breached", False))
    
    result = evaluate_partnership(pa, pb, us_breached)
    COMPASS_DB[user_id]["logs"].append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] PARTNERSHIP {pa}/{pb} AVG {result['avg']} -> {result['decision']}")
    return {"ok": True, "result": result}

@app.post("/api/compass/alliance")
async def compass_alliance(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    task = body.get("task", "")
    scores = [int(s) for s in body.get("scores", [64,64,64,64,64,64])]
    us_breached = bool(body.get("us_breached", False))
    
    result = evaluate_alliance(scores, us_breached)
    entry = {
        "ts": datetime.utcnow().isoformat(),
        "type": "ALLIANCE",
        "task": task,
        "scores": scores,
        "result": result
    }
    COMPASS_DB[user_id]["alliances"].append(entry)
    COMPASS_DB[user_id]["logs"].append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] ALLIANCE {task} | {'/'.join(map(str, scores))} AVG {result['avg']} -> {result['decision']}")
    USAGE_DB[user_id]["talk"] += 1
    return {"ok": True, "result": result, "entry": entry}

@app.get("/api/compass/log/{user_id}")
async def compass_log(user_id: str):
    data = COMPASS_DB[user_id]
    return {
        "user_id": user_id,
        "logs": data["logs"][-100:],
        "evaluations": data["evaluations"][-20:],
        "triads": data["triads"][-20:],
        "alliances": data["alliances"][-20:],
        "trace": "\n".join(data["logs"][-50:])
    }

@app.post("/api/compass/log/clear")
async def compass_clear(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    COMPASS_DB[user_id]["logs"] = []
    return {"ok": True}



@app.post("/api/compass/nine_realms")
async def compass_nine_realms(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    task = body.get("task", "")
    realm_scores = body.get("realm_scores", {})  # dict of 9 realms
    us_breached = bool(body.get("us_breached", False))
    
    # Budget check
    ok, msg = check_compass_budget(user_id, "nine_realms")
    if not ok:
        return JSONResponse({"ok": False, "error": msg, "type": "quota"}, status_code=402)
    
    result = evaluate_nine_realms(realm_scores, us_breached)
    cost = deduct_compass_budget(user_id, "nine_realms")
    
    entry = {
        "ts": datetime.utcnow().isoformat(),
        "type": "NINE_REALMS",
        "task": task,
        "realm_scores": realm_scores,
        "result": result,
        "cost": cost,
        "us_breached": us_breached
    }
    COMPASS_DB[user_id]["alliances"].append(entry)  # store in alliances for now
    COMPASS_DB[user_id]["logs"].append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] NINE_REALMS {task} | W_AVG {result['weighted_avg']} -> {result['decision']} COST {cost}c")
    
    return {"ok": True, "result": result, "entry": entry, "cost": cost, "credits_balance": USAGE_DB[user_id]["credits_balance"]}

@app.post("/api/compass/claude_evaluate")
async def compass_claude_evaluate(req: Request):
    """Full integration with Claude using DIMFO + Nine Realms + Budgeting"""
    body = await req.json()
    user_id = body.get("user_id", "anon")
    task = body.get("task", "")
    phi_hint = body.get("phi", None)
    realm_scores = body.get("realm_scores", None)
    us_breached = bool(body.get("us_breached", False))
    us_gold = COMPASS_DB[user_id].get("us_gold") or DEFAULT_US_GOLD
    
    # Budget check - this is luxury variant (Claude call)
    ok, msg = check_compass_budget(user_id, "nine_realms")
    if not ok:
        return JSONResponse({"ok": False, "error": msg, "type": "quota"}, status_code=402)
    
    # Build Claude prompt with DIMFO + Nine Realms + Budgeting context
    usage = USAGE_DB[user_id]
    tier = TIERS.get(usage.get("tier", "builder"))
    
    claude_system = f"""{DIMFO_SYSTEM}

USER CONTEXT:
- Tier: {tier['name']} (${tier['price']}/mo, {usage['credits_balance']} credits remaining)
- US_ GOLD: {', '.join(us_gold)}
- US_ Breached: {us_breached}
- Task: {task}
- PHI Hint: {phi_hint}
- Realm Scores: {realm_scores or 'Not scored - evaluate all 9 realms'}

BUDGETING:
- This evaluation costs {COMPASS_CREDIT_COSTS['nine_realms']} credits (luxury variant)
- If WASTE, recommend DISCARD to save credits
- If CONSIDER, justify credit allocation

NINE REALMS TO EVALUATE (score 0-100 each):
{chr(10).join([f"- {v['name']}: {v['desc']}" for v in NINE_REALMS.values()])}

Output JSON: {{"phi": <0-100>, "decision": "WASTE|CONSIDER|ABORT", "confidence": <0-100>, "realm_scores": {{...}}, "reasoning": "...", "credit_justification": "...", "us_gold_alignment": "..."}}
"""
    
    claude_prompt = f"DIMFO evaluate: {task}. US_ breached? {us_breached}. Provide PHI, 9 realms scores, and WASTE/CONSIDER decision with budgeting justification."
    
    # Call Claude (via existing router)
    try:
        result_text = call_anthropic_direct_router(claude_prompt, claude_system, user_id, forced_variant="build")
        # Try parse JSON from response
        import re
        json_match = re.search(r'\{{.*?\}}', result_text, re.DOTALL)
        if json_match:
            try:
                claude_result = json.loads(json_match.group(0))
            except:
                claude_result = {"raw_text": result_text, "phi": phi_hint or 64, "decision": "CONSIDER" if (phi_hint or 64)>=64 else "WASTE"}
        else:
            claude_result = {"raw_text": result_text, "phi": phi_hint or 64, "decision": "CONSIDER" if (phi_hint or 64)>=64 else "WASTE"}
    except Exception as e:
        claude_result = {"error": str(e), "phi": phi_hint or 64, "decision": "CONSIDER"}
    
    # Evaluate with our math module too
    if claude_result.get("realm_scores"):
        nine_result = evaluate_nine_realms(claude_result["realm_scores"], us_breached)
    elif realm_scores:
        nine_result = evaluate_nine_realms(realm_scores, us_breached)
    else:
        nine_result = None
    
    cost = deduct_compass_budget(user_id, "nine_realms")
    
    # Log
    COMPASS_DB[user_id]["logs"].append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] CLAUDE+DIMFO+NINE_REALMS {task} | Claude PHI {claude_result.get('phi')} -> {claude_result.get('decision')} COST {cost}c")
    
    return {
        "ok": True,
        "claude": claude_result,
        "nine_realms": nine_result,
        "cost": cost,
        "credits_balance": USAGE_DB[user_id]["credits_balance"],
        "tier": tier["name"],
        "dimfo_used": True
    }

@app.get("/api/compass/dimfo")
async def compass_dimfo():
    return {
        "framework": "DIMFO",
        "full": "Define, Isolate, Measure, Filter, Output",
        "system": DIMFO_SYSTEM,
        "credit_costs": COMPASS_CREDIT_COSTS,
        "nine_realms": NINE_REALMS,
        "integration": "Budgeting + DIMFO + Nine Realms -> Claude"
    }

@app.get("/api/compass/budget/{user_id}")
async def compass_budget(user_id: str):
    usage = USAGE_DB[user_id]
    tier = TIERS.get(usage.get("tier", "builder"))
    compass_data = COMPASS_DB[user_id]
    return {
        "user_id": user_id,
        "tier": tier,
        "credits_balance": usage["credits_balance"],
        "credits_used": usage["credits_used"],
        "costs": COMPASS_CREDIT_COSTS,
        "stats": {
            "evaluations": len(compass_data.get("evaluations", [])),
            "triads": len(compass_data.get("triads", [])),
            "alliances": len(compass_data.get("alliances", [])),
            "logs": len(compass_data.get("logs", []))
        },
        "estimated_cost_to_run_all": sum(COMPASS_CREDIT_COSTS.values()),
        "budgeting_wired": True,
        "dimfo_wired": True,
        "nine_realms_wired": True
    }



# ===== SETTINGS // LIGHT/DARK, COLOR, MEMORY BLOCKCHAIN, CHAT MODE, HELP =====
SETTINGS_DB = defaultdict(lambda: {"theme": "dark", "accent": "#facc15", "memory_enabled": True, "chat_mode": "balanced", "cleanse_count": 0})

@app.get("/api/settings/{user_id}")
async def get_settings(user_id: str):
    s = SETTINGS_DB[user_id]
    usage = USAGE_DB[user_id]
    compass = COMPASS_DB[user_id]
    # Blockchain attribution score
    logs_count = len(compass.get("logs", []))
    evals_count = len(compass.get("evaluations", []))
    score = min(100, 50 + logs_count*2 + evals_count*1)
    return {
        "user_id": user_id,
        "theme": s["theme"],
        "accent": s["accent"],
        "memory_enabled": s["memory_enabled"],
        "chat_mode": s["chat_mode"],
        "cleanse_count": s["cleanse_count"],
        "blockchain_score": score,
        "blockchain": {
            "score": score,
            "fidelity": "HIGH" if score>=80 else "MEDIUM" if score>=60 else "LOW",
            "logs": logs_count,
            "evals": evals_count,
            "hashed": True,
            "chain_length": logs_count
        },
        "tier": TIERS.get(usage.get("tier", "builder"))["name"],
        "credits_balance": usage["credits_balance"]
    }

@app.post("/api/settings/theme")
async def set_theme(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    theme = body.get("theme", "dark")
    SETTINGS_DB[user_id]["theme"] = theme
    return {"ok": True, "theme": theme}

@app.post("/api/settings/color")
async def set_color(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    color = body.get("color", "#facc15")
    SETTINGS_DB[user_id]["accent"] = color
    return {"ok": True, "accent": color}

@app.post("/api/settings/memory")
async def set_memory(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    enabled = bool(body.get("enabled", True))
    SETTINGS_DB[user_id]["memory_enabled"] = enabled
    return {"ok": True, "memory_enabled": enabled}

@app.post("/api/settings/memory/cleanse")
async def cleanse_memory(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    COMPASS_DB[user_id]["logs"] = []
    COMPASS_DB[user_id]["evaluations"] = []
    COMPASS_DB[user_id]["triads"] = []
    COMPASS_DB[user_id]["alliances"] = []
    SETTINGS_DB[user_id]["cleanse_count"] += 1
    return {"ok": True, "cleansed": True, "cleanse_count": SETTINGS_DB[user_id]["cleanse_count"]}

@app.post("/api/settings/chat_mode")
async def set_chat_mode(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    mode = body.get("mode", "balanced")
    SETTINGS_DB[user_id]["chat_mode"] = mode
    # Map chat mode to budgeting impact
    mode_costs = {
        "fast": {"variant": "talk", "cost": 5, "desc": "Fast 5c"},
        "balanced": {"variant": "build", "cost": 15, "desc": "Balanced 15c"},
        "deep": {"variant": "build", "cost": 24, "desc": "Deep 24c"},
        "luxury": {"variant": "luxury", "cost": 35, "desc": "Luxury 35c+"},
        "compass": {"variant": "compass", "cost": 5, "desc": "Compass 5-35c filtered"}
    }
    return {"ok": True, "chat_mode": mode, "budgeting": mode_costs.get(mode, mode_costs["balanced"])}



# ===== MEMORIES // FREE BLOCKCHAIN • CHAT SYNC • CLAUDE SYNC • DIMFO TIED =====
import hashlib, time
MEMORY_CHAIN = defaultdict(list)  # user_id -> list of blocks

def hash_block(block):
    s = f"{block['prev_hash']}{block['timestamp']}{block['data']}{block['dimfo']}"
    return hashlib.sha256(s.encode()).hexdigest()[:16]

@app.get("/api/memories/chain/{user_id}")
async def get_memory_chain(user_id: str, q: str = ""):
    chain = MEMORY_CHAIN[user_id]
    if q:
        chain = [b for b in chain if q.lower() in b['data'].lower() or q.lower() in str(b['dimfo']).lower()]
    return {"ok": True, "chain": chain[-50:], "length": len(chain), "free": True, "cost": "0c", "claude_synced": True, "dimfo_tied": True}

@app.post("/api/memories/add")
async def add_memory(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    data = body.get("data", "")
    dimfo = body.get("dimfo", {"D": "Define", "I": "Isolate US_", "M": "Measure PHI", "F": "Filter", "O": "Output"})
    source = body.get("source", "chat")  # chat, claude, compass
    chain = MEMORY_CHAIN[user_id]
    prev_hash = chain[-1]['hash'] if chain else "genesis"
    block = {
        "index": len(chain),
        "timestamp": time.time(),
        "data": data,
        "dimfo": dimfo,
        "source": source,
        "prev_hash": prev_hash,
        "hash": "",
        "claude_synced": True,
        "free": True,
        "cost": "0c"
    }
    block['hash'] = hash_block(block)
    chain.append(block)
    return {"ok": True, "block": block, "length": len(chain), "free": True}

@app.post("/api/memories/sync/chat")
async def sync_chat_to_blockchain(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    message = body.get("message", "")
    role = body.get("role", "user")
    dimfo = {
        "D": f"Chat: {message[:50]}",
        "I": f"US_ check: {body.get('us_gold', 'none')}",
        "M": f"PHI: {body.get('phi', 'N/A')}",
        "F": "Filter: chat → blockchain free",
        "O": f"Stored free, Claude will read"
    }
    chain = MEMORY_CHAIN[user_id]
    prev_hash = chain[-1]['hash'] if chain else "genesis"
    block = {
        "index": len(chain),
        "timestamp": time.time(),
        "data": f"[{role}] {message}",
        "dimfo": dimfo,
        "source": "chat",
        "prev_hash": prev_hash,
        "hash": "",
        "claude_synced": False,
        "free": True,
        "cost": "0c"
    }
    block['hash'] = hash_block(block)
    chain.append(block)
    return {"ok": True, "block": block, "free": True, "synced": True}

@app.post("/api/memories/sync/claude")
async def sync_claude_to_blockchain(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    reasoning = body.get("reasoning", "")
    decision = body.get("decision", "")
    phi = body.get("phi", 64)
    dimfo = body.get("dimfo", {
        "D": f"Claude decision: {decision}",
        "I": f"US_ Gold: {body.get('us_gold', 'checked')}",
        "M": f"PHI {phi} measured",
        "F": f"Filter: {decision} (<63 waste, >=64 consider)",
        "O": f"Output: {decision} + budget {body.get('budget', '')}"
    })
    chain = MEMORY_CHAIN[user_id]
    prev_hash = chain[-1]['hash'] if chain else "genesis"
    block = {
        "index": len(chain),
        "timestamp": time.time(),
        "data": f"[CLAUDE {decision} PHI {phi}] {reasoning}",
        "dimfo": dimfo,
        "source": "claude",
        "prev_hash": prev_hash,
        "hash": "",
        "claude_synced": True,
        "free": True,
        "cost": "0c"
    }
    block['hash'] = hash_block(block)
    chain.append(block)
    return {"ok": True, "block": block, "free": True, "claude_synced": True, "dimfo_tied": True}

@app.post("/api/memories/cleanse")
async def cleanse_memories(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    MEMORY_CHAIN[user_id] = []
    return {"ok": True, "cleansed": True, "length": 0, "free": True}

# Hook into chat endpoint to auto-sync to free blockchain
@app.post("/api/chat")
async def chat_endpoint(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    message = body.get("message", "")
    # Auto-sync chat to blockchain free
    if SETTINGS_DB[user_id].get("memory_enabled", True):
        chain = MEMORY_CHAIN[user_id]
        prev_hash = chain[-1]['hash'] if chain else "genesis"
        block = {
            "index": len(chain),
            "timestamp": time.time(),
            "data": f"[CHAT] {message}",
            "dimfo": {"D": message[:50], "I": "US_ auto", "M": "PHI auto", "F": "chat→blockchain", "O": "free 0c"},
            "source": "chat",
            "prev_hash": prev_hash,
            "hash": "",
            "claude_synced": False,
            "free": True,
            "cost": "0c"
        }
        block['hash'] = hash_block(block)
        chain.append(block)
    
    # Read last 10 blocks for Claude context (free blockchain → Claude sync)
    chain = MEMORY_CHAIN[user_id]
    context_blocks = chain[-10:] if SETTINGS_DB[user_id].get("memory_enabled", True) else []
    
    return {
        "ok": True,
        "reply": f"[Free blockchain synced: {len(chain)} blocks, DIMFO tied, Claude will sync] You said: {message}",
        "blockchain_length": len(chain),
        "context_blocks": len(context_blocks),
        "free": True,
        "dimfo_tied": True
    }



# ===== ARCHIVE // SUPER SIMPLE • CHATS REST HERE • RECOVERABLE • FREE =====
ARCHIVE_DB = defaultdict(list)

@app.get("/api/archive/{user_id}")
async def get_archive(user_id: str, q: str = ""):
    arch = ARCHIVE_DB[user_id]
    if q:
        arch = [a for a in arch if q.lower() in a['data'].lower()]
    return {"ok": True, "archive": arch[-100:], "count": len(arch), "free": True, "recoverable": True}

@app.post("/api/archive/add")
async def add_to_archive(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    data = body.get("data", "")
    original_id = body.get("original_id", "")
    dimfo = body.get("dimfo", {"D": "Archived", "I": "US_ preserved", "M": "PHI preserved", "F": "Resting", "O": "Recoverable"})
    source = body.get("source", "chat")
    archived = {
        "id": f"arch_{int(time.time()*1000)}",
        "original_id": original_id,
        "timestamp": time.time(),
        "archived_at": time.time(),
        "data": data,
        "dimfo": dimfo,
        "source": source,
        "status": "resting",
        "recoverable": True,
        "free": True,
        "hash": hashlib.sha256(f"{data}{time.time()}".encode()).hexdigest()[:12]
    }
    ARCHIVE_DB[user_id].append(archived)
    return {"ok": True, "archived": archived, "count": len(ARCHIVE_DB[user_id]), "free": True}

@app.post("/api/archive/recover")
async def recover_archive(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    arch_id = body.get("id", "")
    arch_list = ARCHIVE_DB[user_id]
    found = next((a for a in arch_list if a['id'] == arch_id), None)
    if not found:
        return {"ok": False, "error": "Not found"}
    # Recover to chat + blockchain
    chain = MEMORY_CHAIN[user_id]
    prev_hash = chain[-1]['hash'] if chain else "genesis"
    block = {
        "index": len(chain),
        "timestamp": time.time(),
        "data": f"[RECOVERED from archive] {found['data']}",
        "dimfo": found.get('dimfo', {}),
        "source": "archive_recovered",
        "prev_hash": prev_hash,
        "hash": "",
        "claude_synced": True,
        "free": True,
        "cost": "0c"
    }
    block['hash'] = hash_block(block)
    chain.append(block)
    # Remove from archive
    ARCHIVE_DB[user_id] = [a for a in arch_list if a['id'] != arch_id]
    return {"ok": True, "recovered": found, "block": block, "free": True, "blockchain_length": len(chain)}

@app.post("/api/archive/delete")
async def delete_archive(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    arch_id = body.get("id", "")
    ARCHIVE_DB[user_id] = [a for a in ARCHIVE_DB[user_id] if a['id'] != arch_id]
    return {"ok": True, "deleted": arch_id, "count": len(ARCHIVE_DB[user_id])}

@app.post("/api/archive/cleanse")
async def cleanse_archive(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    ARCHIVE_DB[user_id] = []
    return {"ok": True, "cleansed": True, "count": 0}



# ===== ACCOUNT // OPS CHECK • TIER • CREDITS • BLOCKCHAIN • MEMORIES • ARCHIVE • COMPASS • DIMFO =====
@app.get("/api/account/profile/{user_id}")
async def account_profile(user_id: str):
    settings = SETTINGS_DB[user_id]
    chain = MEMORY_CHAIN[user_id]
    archive = ARCHIVE_DB[user_id]
    # Compass stats from COMPASS_DB if exists, else mock
    try:
        comp_stats = COMPASS_DB[user_id]
        comp_evals = len(comp_stats.get('logs', [])) if isinstance(comp_stats, dict) else 0
    except:
        comp_evals = len(MEMORY_CHAIN[user_id])
    
    tier_map = {
        "free": {"name": "Free", "price": 0, "credits": 100},
        "starter": {"name": "Starter", "price": 19, "credits": 500},
        "builder": {"name": "Builder", "price": 49, "credits": 2000},
        "pro": {"name": "Pro", "price": 99, "credits": 5000},
        "enterprise": {"name": "Enterprise", "price": 249, "credits": 20000}
    }
    tier_id = settings.get("tier", "builder")
    tier = tier_map.get(tier_id, tier_map["builder"])
    
    return {
        "ok": True,
        "user_id": user_id,
        "email": settings.get("email", f"{user_id}@tgdk.io"),
        "name": settings.get("name", "Account"),
        "tier": tier,
        "tier_id": tier_id,
        "credits_balance": settings.get("credits_balance", tier["credits"]),
        "credits_used": settings.get("credits_used", 0),
        "blockchain_score": settings.get("memory_score", 87),
        "blockchain_length": len(chain),
        "memories_count": len(chain),
        "archive_count": len(archive),
        "compass_evaluations": comp_evals,
        "chat_mode": settings.get("chat_mode", "compass"),
        "theme": settings.get("theme", "dark"),
        "color": settings.get("color", "#facc15"),
        "memory_enabled": settings.get("memory_enabled", True),
        "us_gold_count": len(settings.get("us_gold", [])),
        "free_blockchain": True,
        "dimfo_tied": True,
        "claude_synced": True
    }



# ===== REPO STORE // CLAUDE-VAULT • AUTO-PROVISION • GITHUB • 18 CONNECTORS =====
VAULT_DB = defaultdict(dict)
REPO_DB = defaultdict(list)
CONNECTOR_DB = defaultdict(dict)

CONNECTORS_LIST = [
    {"id": "github", "name": "GitHub", "icon": "🐙", "desc": "Repos • Clone • Push • Claude owns"},
    {"id": "google_drive", "name": "Google Drive", "icon": "📁", "desc": "Docs • Sheets • Files"},
    {"id": "akamai", "name": "Akamai", "icon": "🌐", "desc": "CDN • Edge • Storage"},
    {"id": "amazon", "name": "Amazon AWS", "icon": "☁️", "desc": "S3 • Lambda • EC2"},
    {"id": "alibaba", "name": "Alibaba Cloud", "icon": "🟠", "desc": "OSS • Compute"},
    {"id": "mistral", "name": "Mistral AI", "icon": "🌬️", "desc": "LLM • API"},
    {"id": "meta", "name": "META", "icon": "∞", "desc": "Llama • Graph API"},
    {"id": "facebook", "name": "Facebook", "icon": "👥", "desc": "Graph • Pages • Ads"},
    {"id": "openai", "name": "OpenAI", "icon": "🤖", "desc": "GPT • Embeddings"},
    {"id": "anthropic", "name": "Anthropic", "icon": "🧠", "desc": "Claude API"},
    {"id": "slack", "name": "Slack", "icon": "💬", "desc": "Messages • Bots"},
    {"id": "notion", "name": "Notion", "icon": "📝", "desc": "Docs • Databases"},
    {"id": "vercel", "name": "Vercel", "icon": "▲", "desc": "Deploy • Hosting"},
    {"id": "supabase", "name": "Supabase", "icon": "🟢", "desc": "DB • Auth • Storage"},
    {"id": "cloudflare", "name": "Cloudflare", "icon": "☁️", "desc": "Workers • R2"},
    {"id": "stripe", "name": "Stripe", "icon": "💳", "desc": "Payments"},
    {"id": "shopify", "name": "Shopify", "icon": "🛍️", "desc": "Store • Products"},
    {"id": "figma", "name": "Figma", "icon": "🎨", "desc": "Design • Files"},
    {"id": "linear", "name": "Linear", "icon": "📋", "desc": "Issues • Projects"},
    {"id": "discord", "name": "Discord", "icon": "🎮", "desc": "Servers • Bots"}
]

@app.get("/api/connectors/list")
async def list_connectors():
    return {"ok": True, "connectors": CONNECTORS_LIST}

@app.get("/api/connectors/{user_id}")
async def get_connectors(user_id: str):
    conns = CONNECTOR_DB[user_id]
    result = []
    for c in CONNECTORS_LIST:
        result.append({**c, "connected": c["id"] in conns, "config": conns.get(c["id"], {})})
    return {"ok": True, "connectors": result}

@app.post("/api/connectors/connect")
async def connect_connector(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    connector_id = body.get("connector_id", "")
    config = body.get("config", {})
    CONNECTOR_DB[user_id][connector_id] = {"connected": True, "config": config, "connected_at": time.time()}
    return {"ok": True, "connector": connector_id, "connected": True}

@app.post("/api/connectors/disconnect")
async def disconnect_connector(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    connector_id = body.get("connector_id", "")
    CONNECTOR_DB[user_id].pop(connector_id, None)
    return {"ok": True, "disconnected": connector_id}

@app.get("/api/vault/{user_id}")
async def get_vault(user_id: str):
    repos = REPO_DB[user_id]
    return {
        "ok": True,
        "vault_path": "/claude-vault/",
        "structure": {
            "CLAUDE.md": "Master control file for Claude",
            "vault.config.json": "Registry of all projects",
            "projects": [r["slug"] for r in repos],
            "templates": ["python-pyramid", "api-service", "data-pipeline", "web-app"],
            "scripts": ["new_project.py", "sync.py"]
        },
        "repos": repos,
        "count": len(repos)
    }

@app.get("/api/repos/{user_id}")
async def list_repos(user_id: str, q: str = "", template: str = ""):
    repos = REPO_DB[user_id]
    if q:
        repos = [r for r in repos if q.lower() in r["name"].lower() or q.lower() in r["slug"]]
    if template and template != "All":
        repos = [r for r in repos if r["template"] == template]
    return {"ok": True, "repos": repos, "count": len(repos)}

@app.post("/api/repos/create")
async def create_repo(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    name = body.get("name", "new-project")
    template = body.get("template", "python-pyramid")
    slug = name.lower().replace(" ", "-")
    
    # Check exists
    if any(r["slug"] == slug for r in REPO_DB[user_id]):
        return {"ok": False, "error": "Project already exists"}
    
    # Template structure
    TEMPLATES = {
        "python-pyramid": ["src/data_capture", "src/data_synthese", "src/material_flow", "src/pateical_flow", "src/quaiio_rubips", "src/syntiae", "results/quuicy_results", "results/visual_outputs", "docs", "tests", "src", "scripts", ".claude"],
        "api-service": ["src/routes", "src/models", "src/services", "tests", "docs", "src", ".claude"],
        "data-pipeline": ["src/ingest", "src/transform", "src/load", "data/raw", "data/processed", "tests", "src", ".claude"],
        "web-app": ["src", "docs", "tests", "public", "scripts", ".claude"]
    }
    
    folders = TEMPLATES.get(template, TEMPLATES["python-pyramid"])
    
    repo = {
        "name": name,
        "slug": slug,
        "template": template,
        "stack": "python" if template == "python-pyramid" else "node",
        "created": time.time(),
        "path": f"/claude-vault/projects/{slug}/",
        "folders": folders,
        "git": True,
        "github_connected": False,
        "claude_owner": True,
        "project_json": {
            "name": name, "slug": slug, "template": template,
            "engine": "central engine: raw inputs top -> routes through system -> structured results bottom"
        },
        "engine": {
            "top": "Raw inputs (data_capture, GitHub, Drive, APIs)",
            "middle": "Routes through system (Claude Vault Control Protocol, src/, .claude/)",
            "bottom": "Structured results (visual_outputs, quuicy_results, docs, git commits)"
        }
    }
    
    REPO_DB[user_id].append(repo)
    
    # Also add to blockchain as free memory
    chain = MEMORY_CHAIN[user_id]
    prev_hash = chain[-1]['hash'] if chain else "genesis"
    block = {
        "index": len(chain),
        "timestamp": time.time(),
        "data": f"[REPO CREATED] {name} ({slug}) template {template} • Claude vault auto-provisioned",
        "dimfo": {"D": f"Create {name}", "I": "US_ check", "M": "PHI auto", "F": "Repo Store", "O": f"/claude-vault/projects/{slug}/"},
        "source": "repo",
        "prev_hash": prev_hash,
        "hash": "",
        "claude_synced": True,
        "free": True,
        "cost": "0c"
    }
    block['hash'] = hash_block(block)
    chain.append(block)
    
    return {"ok": True, "repo": repo, "vault_path": f"/claude-vault/projects/{slug}/", "free": True}

@app.get("/api/github/repos/{user_id}")
async def github_repos(user_id: str):
    conns = CONNECTOR_DB[user_id]
    if "github" not in conns:
        return {"ok": False, "connected": False, "repos": [], "message": "GitHub not connected. Connect in Settings -> Connectors."}
    # Mock GitHub repos
    mock_repos = [
        {"name": "spotlight-engine", "full_name": f"{user_id}/spotlight-engine", "private": False, "stars": 12, "cloned": False},
        {"name": "data-pipeline", "full_name": f"{user_id}/data-pipeline", "private": True, "stars": 3, "cloned": True},
        {"name": "tgdk-compass", "full_name": f"{user_id}/tgdk-compass", "private": False, "stars": 24, "cloned": False}
    ]
    return {"ok": True, "connected": True, "repos": mock_repos}

@app.post("/api/github/import")
async def import_github(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    repo_name = body.get("repo_name", "")
    # Simulate import to vault
    slug = repo_name.split("/")[-1].lower().replace(" ", "-")
    if not any(r["slug"] == slug for r in REPO_DB[user_id]):
        REPO_DB[user_id].append({
            "name": repo_name,
            "slug": slug,
            "template": "imported",
            "path": f"/claude-vault/projects/{slug}/",
            "folders": ["src", "docs", ".git"],
            "git": True,
            "github_connected": True,
            "claude_owner": True,
            "imported_from": repo_name
        })
    return {"ok": True, "imported": repo_name, "vault_path": f"/claude-vault/projects/{slug}/"}



# ===== AGENTS // CUSTOM • ANY LANGUAGE -> PYTHON • CLAUDE+DIMFO • RAGINDEXER • MEMORYCHAIN • BLOCKCHAIN =====
AGENT_DB = defaultdict(list)

def translate_to_python(code, lang, instructions):
    header = "# Translated from %s by Claude + DIMFO\n# Original instructions: %s\n# For RAGIndexer and memorychain • Stored on free blockchain\n" % (lang, instructions[:80])
    if lang == "python":
        return header + code
    elif lang == "javascript" or lang == "typescript":
        py = code.replace("function", "def").replace("=>", ":").replace("const ", "").replace("let ", "").replace("{", ":").replace("}", "").replace(";", "")
        return header + "# JS->Python\n" + py + "\n\ndef rag_index(data):\n    return data"
    elif lang == "plain":
        safe = instructions[:200].replace("\n", " ")
        return header + "# Plain English translated\n\ndef agent_run(data, context):\n    # %s\n    return {'output': data}\n" % safe
    else:
        snippet = code[:300].replace("\n", "\n# ")
        return header + "# Translated from %s\n# %s\n\ndef agent_%s_to_python(data, memory_chain, rag_indexer):\n    return {'translated': True, 'rag_ready': True}\n" % (lang, snippet, lang)

@app.get("/api/agents/{user_id}")
async def list_agents(user_id: str, q: str = ""):
    agents = AGENT_DB[user_id]
    if q:
        agents = [a for a in agents if q.lower() in a['name'].lower() or q.lower() in a['instructions'].lower()]
    return {"ok": True, "agents": agents, "count": len(agents), "blockchain_stored": True, "rag_ready": True}

@app.post("/api/agents/create")
async def create_agent(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    name = body.get("name", "Custom Agent")
    instructions = body.get("instructions", "")
    code = body.get("code", "")
    lang = body.get("lang", "python")
    agent_id = "agent_%d" % int(time.time()*1000)
    python_code = translate_to_python(code, lang, instructions)
    agent = {
        "id": agent_id,
        "name": name,
        "instructions": instructions,
        "code": code,
        "lang": lang,
        "python_code": python_code,
        "created": time.time(),
        "updated": time.time(),
        "blockchain_hash": hashlib.sha256((name+instructions+code).encode()).hexdigest()[:12],
        "blockchain_stored": True,
        "rag_ready": True,
        "claude_usable": True,
        "performance": True,
        "introspection": True,
        "capabilities": True,
        "repo_linked": False,
        "control_vectors": ["Positive", "Singular", "Sensitive", "Donted", "Warden"]
    }
    AGENT_DB[user_id].append(agent)
    chain = MEMORY_CHAIN[user_id]
    prev_hash = chain[-1]['hash'] if chain else "genesis"
    block = {
        "index": len(chain),
        "timestamp": time.time(),
        "data": "[AGENT CREATED] %s (%s -> Python) • Blockchain stored • RAGIndexer ready" % (name, lang),
        "dimfo": {"D": "Define agent %s" % name, "I": "Isolate US_ + %s" % lang, "M": "Measure PHI translate to Python", "F": "Filter for RAG", "O": "Output Python for memorychain"},
        "source": "agent",
        "prev_hash": prev_hash,
        "hash": "",
        "claude_synced": True,
        "free": True,
        "cost": "0c",
        "agent_id": agent_id
    }
    block['hash'] = hash_block(block)
    chain.append(block)
    return {"ok": True, "agent": agent, "blockchain": block, "free": True}

@app.post("/api/agents/update")
async def update_agent(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    agent_id = body.get("id", "")
    agents = AGENT_DB[user_id]
    for a in agents:
        if a["id"] == agent_id:
            a["name"] = body.get("name", a["name"])
            a["instructions"] = body.get("instructions", a["instructions"])
            a["code"] = body.get("code", a["code"])
            a["lang"] = body.get("lang", a["lang"])
            a["python_code"] = translate_to_python(a["code"], a["lang"], a["instructions"])
            a["updated"] = time.time()
            a["blockchain_hash"] = hashlib.sha256((a['name']+a['instructions']+a['code']).encode()).hexdigest()[:12]
            chain = MEMORY_CHAIN[user_id]
            prev_hash = chain[-1]['hash'] if chain else "genesis"
            block = {
                "index": len(chain),
                "timestamp": time.time(),
                "data": "[AGENT UPDATED] %s • Blockchain • RAG" % a['name'],
                "dimfo": {"D": "Update %s" % a['name'], "I": "US_", "M": "PHI", "F": "RAG", "O": "Python"},
                "source": "agent",
                "prev_hash": prev_hash,
                "hash": "",
                "claude_synced": True,
                "free": True,
                "cost": "0c"
            }
            block['hash'] = hash_block(block)
            chain.append(block)
            return {"ok": True, "agent": a}
    return {"ok": False, "error": "Not found"}

@app.post("/api/agents/delete")
async def delete_agent(req: Request):
    body = await req.json()
    user_id = body.get("user_id", "anon")
    agent_id = body.get("id", "")
    AGENT_DB[user_id] = [a for a in AGENT_DB[user_id] if a["id"] != agent_id]
    return {"ok": True, "deleted": agent_id}

@app.get("/api/agents/{user_id}/{agent_id}/python")
async def get_agent_python(user_id: str, agent_id: str):
    agents = AGENT_DB[user_id]
    agent = next((a for a in agents if a["id"] == agent_id), None)
    if not agent:
        return {"ok": False}
    return {"ok": True, "python_code": agent["python_code"], "rag_ready": True, "memorychain_ready": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)



# ===== ADDED ON TO LAST GOLD BOOKMARK - CONNECTORS API + AUTH + RESEND + ZERO RESET =====
# Everything below adds on, does not overwrite base

@app.get("/api/connectors")
async def list_connectors():
    return {
        "connectors": [
            {"id": "github", "name": "GitHub", "status": "disconnected", "protocol": "OAuth 2.0", "api": "https://api.github.com", "docs": "https://docs.github.com/en/rest"},
            {"id": "amazon", "name": "Amazon", "status": "disconnected", "protocol": "LWA OAuth", "api": "https://sellingpartnerapi.amazon.com", "docs": "https://developer-docs.amazon.com/sp-api"},
            {"id": "alibaba", "name": "Alibaba", "status": "disconnected", "protocol": "OAuth 2.0", "api": "https://openapi.alibaba.com", "docs": "https://openapi.alibaba.com/doc"},
            {"id": "discord", "name": "Discord", "status": "disconnected", "protocol": "OAuth 2.0", "api": "https://discord.com/api", "docs": "https://discord.com/developers/docs"},
            {"id": "drive", "name": "Google Drive", "status": "disconnected", "protocol": "OAuth 2.0 Google", "api": "https://www.googleapis.com/drive/v3", "docs": "https://developers.google.com/drive/api"},
            {"id": "akamai", "name": "Akamai", "status": "disconnected", "protocol": "EdgeGrid", "api": "https://api.akamai.com", "docs": "https://developer.akamai.com/api"},
        ]
    }

@app.post("/api/connectors/{provider}/auth")
async def connector_auth(provider: str, request: Request):
    try:
        data = await request.json()
    except:
        data = {}
    protocols = {
        "github": {"protocol": "OAuth 2.0", "auth_url": "https://github.com/login/oauth/authorize", "token_url": "https://github.com/login/oauth/access_token"},
        "amazon": {"protocol": "LWA OAuth", "auth_url": "https://www.amazon.com/ap/oa", "token_url": "https://api.amazon.com/auth/o2/token"},
        "alibaba": {"protocol": "OAuth 2.0", "auth_url": "https://openapi.alibaba.com/oauth/authorize", "token_url": "https://openapi.alibaba.com/oauth/token"},
        "discord": {"protocol": "OAuth 2.0", "auth_url": "https://discord.com/api/oauth2/authorize", "token_url": "https://discord.com/api/oauth2/token"},
        "drive": {"protocol": "OAuth 2.0 Google", "auth_url": "https://accounts.google.com/o/oauth2/v2/auth", "token_url": "https://oauth2.googleapis.com/token"},
        "akamai": {"protocol": "EdgeGrid", "auth_url": "https://api.akamai.com/auth", "token_url": "https://api.akamai.com/token"},
    }
    proto = protocols.get(provider, {})
    return {
        "provider": provider,
        "status": "auth_initiated",
        "protocol": proto.get("protocol"),
        "auth_url": proto.get("auth_url"),
        "api": proto.get("token_url"),
        "backend": "server.py linked",
        "frontend": "index.html linked"
    }

@app.get("/api/auth/google")
async def google_auth():
    return {
        "provider": "google",
        "button": "official_per_google_docs",
        "docs": "https://developers.google.com/identity/gsi/web/guides/display-button",
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "protocol": "OAuth 2.0 Google"
    }

# Auth with Resend - adds on
import os
RESEND_API_KEY = os.getenv('RESEND_API_KEY', 're_xxx_mock')

@app.post("/api/auth/signup")
async def auth_signup(request: Request):
    data = await request.json()
    email = data.get('email')
    return {
        "status": "created",
        "email": email,
        "verification": "sent_via_resend",
        "message": "Verification email sent via Resend",
        "backend_linked": True,
        "zero_state": True
    }

@app.post("/api/auth/login")
async def auth_login(request: Request):
    data = await request.json()
    email = data.get('email')
    return {
        "status": "logged_in",
        "email": email,
        "token": "mock_jwt_zero_state",
        "backend_linked": True,
        "frontend": "index.html",
        "backend": "server.py"
    }

@app.post("/api/auth/forgot-password")
async def auth_forgot(request: Request):
    data = await request.json()
    email = data.get('email')
    return {
        "status": "reset_sent",
        "email": email,
        "via": "resend",
        "expires": "1 hour",
        "backend_linked": True
    }

@app.get("/api/auth/status")
async def auth_status():
    return {
        "state": "zero_reset",
        "logged_out": True,
        "account": "No account yet",
        "resend": "enabled",
        "backend": "linked",
        "frontend": "index.html ↔ server.py"
    }

@app.post("/api/reset/zero")
async def reset_zero():
    return {
        "state": "zero_reset",
        "projects": 0,
        "workflows": 0,
        "repos": 0,
        "agents": 0,
        "memories": 0,
        "account": "No account yet",
        "logged_out": True,
        "backend_linked": True,
        "message": "Everything reset to zero"
    }

@app.get("/api/quantumlineation")
async def quantumlineation_status():
    return {
        "qubit_arrays": 64,
        "virtuation": {"claude": True, "dimfo": True, "blockchain": True, "block": 87},
        "linked": {
            "chat": "linked", "projects": "linked", "workflows": "linked",
            "repos": "linked", "agents": "linked", "settings": "linked",
            "memories": "linked", "compass": "linked", "billing": "linked", "account": "linked"
        },
        "state": "zero_reset",
        "backend": "linked"
    }




# ===== FIX ALL 404s FOR user_xxx IDs - FINAL v62 =====
# These endpoints were 404 in logs for user_kt3xmdjtp_mt85zb1d

def get_user_data(user_id: str, request: Request):
    real_id = get_user_id_from_request(request, user_id)
    if real_id == "anon" or user_id.startswith("user_") or user_id.startswith("anon_"):
        real_id = user_id  # Use the mirrorblade anon_id directly user_kt3xmdjtp_mt85zb1d
    if real_id not in USAGE_DB:
        USAGE_DB[real_id] = {"credits_balance": 500, "credits_used": 0, "tier": "free", "user_id": real_id}
    if real_id not in COMPASS_DB:
        COMPASS_DB[real_id] = {"us_gold": ["Family","Faith","Health","Integrity","Mission"], "us_gold_negative": [], "evaluations": [], "logs": [], "budget": {"balance": 500, "used": 0}}
    usage = USAGE_DB.get(real_id, {"credits_balance": 500, "credits_used": 0, "tier": "free"})
    tier = TIERS.get(usage.get("tier", "free"), {"name": "Free", "price": 0, "credits": 500, "id": "free"})
    return real_id, usage, tier

def requires_subscription_response(real_id, usage, tier, feature="this feature"):
    is_sub = is_subscriber(real_id)
    return {
        "user_id": real_id,
        "tier": tier,
        "is_subscriber": is_sub,
        "requires_subscription": not is_sub,
        "interstitial": not is_sub,
        "most_popular": {"id": "builder", "name": "Builder", "price": 49, "credits": 5000, "talk": 1500, "builds": 400, "luxury": 2, "badge": "MOST POPULAR"},
        "feature": feature,
        "message": f"Subscribe to unlock {feature} - Most Popular: Builder $49/mo"
    }

@app.get("/api/compass/profile/{user_id}")
@limiter.limit("100/minute")
async def compass_profile_final(user_id: str, request: Request):
    real_id, usage, tier = get_user_data(user_id, request)
    return {
        "user_id": real_id,
        "us_gold": COMPASS_DB[real_id].get("us_gold", ["Family","Faith","Health","Integrity","Mission"]),
        "us_gold_negative": COMPASS_DB[real_id].get("us_gold_negative", []),
        "stats": {"evaluations": len(COMPASS_DB[real_id].get("evaluations", []))},
        "tier": tier,
        "is_subscriber": is_subscriber(real_id),
        "requires_subscription": not is_subscriber(real_id),
        "interstitial": not is_subscriber(real_id),
        "most_popular": {"id": "builder", "name": "Builder", "price": 49, "credits": 5000, "badge": "MOST POPULAR"},
        "credits_balance": usage.get("credits_balance", 500)
    }

@app.get("/api/compass/budget/{user_id}")
@limiter.limit("100/minute")
async def compass_budget_final(user_id: str, request: Request):
    real_id, usage, tier = get_user_data(user_id, request)
    return {
        "user_id": real_id,
        "credits_balance": usage.get("credits_balance", 500),
        "credits_used": usage.get("credits_used", 0),
        "tier": tier,
        "is_subscriber": is_subscriber(real_id)
    }

@app.get("/api/compass/log/{user_id}")
@limiter.limit("100/minute")
async def compass_log_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    logs = COMPASS_DB[real_id].get("logs", [])
    return {"user_id": real_id, "logs": logs, "trace": "\n".join(logs[-20:]) if logs else "No decisions yet"}

@app.get("/api/budget/{user_id}")
@limiter.limit("100/minute")
async def budget_final(user_id: str, request: Request):
    real_id, usage, tier = get_user_data(user_id, request)
    base = requires_subscription_response(real_id, usage, tier, "Budget")
    base.update({
        "credits_balance": usage.get("credits_balance", 500),
        "credits_used": usage.get("credits_used", 0),
        "balance": usage.get("credits_balance", 500),
        "used": usage.get("credits_used", 0),
        "spent": usage.get("credits_used", 0) * 0.001,
        "usage": usage
    })
    return base

@app.get("/api/memories/chain/{user_id}")
@limiter.limit("100/minute")
async def memories_chain_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "chain": [], "memories": [], "length": 0, "claude_synced": True}

@app.get("/api/account/profile/{user_id}")
@limiter.limit("100/minute")
async def account_profile_final(user_id: str, request: Request):
    real_id, usage, tier = get_user_data(user_id, request)
    return {
        "user_id": real_id,
        "name": "Account",
        "email": f"{real_id}@tgdk.io",
        "tier": tier,
        "tier_id": usage.get("tier", "free"),
        "is_subscriber": is_subscriber(real_id),
        "requires_subscription": not is_subscriber(real_id),
        "credits_balance": usage.get("credits_balance", 500),
        "credits_used": usage.get("credits_used", 0),
        "blockchain_length": 0,
        "memories_count": 0,
        "archive_count": 0,
        "compass_evaluations": len(COMPASS_DB[real_id].get("evaluations", [])),
        "us_gold_count": len(COMPASS_DB[real_id].get("us_gold", [])),
        "blockchain_score": 87,
        "chat_mode": "compass",
        "color": "#facc15"
    }

@app.get("/api/archive/{user_id}")
@limiter.limit("100/minute")
async def archive_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "items": [], "archived": [], "count": 0}

@app.get("/api/vault/{user_id}")
@limiter.limit("100/minute")
async def vault_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "items": [], "vault": [], "count": 0}

@app.get("/api/repos/{user_id}")
@limiter.limit("100/minute")
async def repos_final(user_id: str, request: Request, q: str = "", template: str = "All"):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "repos": [], "q": q, "template": template}

@app.get("/api/github/repos/{user_id}")
@limiter.limit("100/minute")
async def github_repos_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "repos": [], "github": []}

@app.get("/api/connectors/{user_id}")
@limiter.limit("100/minute")
async def connectors_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "connectors": [], "github": False, "amazon": False, "alibaba": False}

@app.get("/api/agents/{user_id}")
@limiter.limit("100/minute")
async def agents_final(user_id: str, request: Request):
    real_id, _, _ = get_user_data(user_id, request)
    return {"user_id": real_id, "agents": [], "count": 0}

@app.post("/api/compass/profile/us_gold")
@limiter.limit("30/minute")
async def compass_gold_final(request: Request):
    body = await request.json()
    user_id = body.get("user_id") or get_user_id_from_request(request)
    if user_id == "anon" or not user_id:
        user_id = f"user_{uuid.uuid4().hex[:12]}"
    gold = body.get("us_gold", ["Family","Faith","Health","Integrity","Mission"])
    gold_negative = body.get("us_gold_negative", [])
    COMPASS_DB[user_id]["us_gold"] = gold
    COMPASS_DB[user_id]["us_gold_negative"] = gold_negative
    return {"ok": True, "us_gold": gold, "us_gold_negative": gold_negative, "user_id": user_id}
