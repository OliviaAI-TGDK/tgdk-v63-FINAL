import os
import json
import subprocess
import tempfile
import hashlib
import logging
import uuid
import asyncio
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple

from fastapi import FastAPI, HTTPException, UploadFile, File, Request, Depends, Header, Query
from fastapi.responses import JSONResponse, FileResponse
from fastapi.security import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

import magic
import asyncpg
import ipfshttpclient

if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", include_in_schema=False)
async def root():
    return FileResponse("index.html") if os.path.exists("index.html") else {"status":"ok"}# force default path to /data if not set
if not os.path.exists("default_blockchain_file.json") and os.path.exists("/data/default_blockchain_file.json"):
    os.symlink("/data/default_blockchain_file.json", "default_blockchain_file.json")
# ======================
# 1. Configuration (Auto-loaded from Fly.io environment)
# ======================
# Satellite
SATELLITE_ID = os.getenv("FLY_MACHINE_ID", "unknown")
OLIVIA_AI_KEY = os.getenv("OLIVIA_AI_KEY", "")
GOBLIN_PATH = os.getenv("GOBLIN_PATH", "./target/release/goblin_mirrorblade")
EXPECTED_GOBLIN_HASH = os.getenv("EXPECTED_GOBLIN_HASH", "")
FLY_REGION = os.getenv("FLY_REGION", "iad")
RATE_LIMIT = os.getenv("RATE_LIMIT", "100/minute")

# XEM (Symbol)
XEM_NETWORK = os.getenv("XEM_NETWORK", "testnet")  # or "mainnet"
XEM_NODE_URL = os.getenv("XEM_NODE_URL", "http://localhost:3000")
XEM_PRIVATE_KEY = os.getenv("XEM_PRIVATE_KEY", "")
XEM_PUBLIC_KEY = os.getenv("XEM_PUBLIC_KEY", "")
XEM_MOSAIC_CREATOR = os.getenv("XEM_MOSAIC_CREATOR", "")

# Shrinkwrap.NET (replaces IPFS Cluster + Filecoin)
SHRINKWRAP_API = os.getenv("SHRINKWRAP_API", "http://localhost:9094")
SHRINKWRAP_SECRET = os.getenv("SHRINKWRAP_SECRET", "")

# PostgreSQL
DATABASE_URL = os.getenv("DATABASE_URL", "postgres://user:password@localhost:5432/dbname")

# Validate required secrets
if not OLIVIA_AI_KEY:
    raise ValueError("OLIVIA_AI_KEY environment variable is required.")
if not XEM_PRIVATE_KEY:
    raise ValueError("XEM_PRIVATE_KEY environment variable is required.")
if not SHRINKWRAP_SECRET:
    raise ValueError("SHRINKWRAP_SECRET environment variable is required.")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("satellite_server.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# Set the IPFS address (default to localhost)
IPFS_ADDRESS = os.getenv("IPFS_ADDRESS", "/ip4/127.0.0.1/tcp/5001")

# Export the IPFS_ADDRESS for other modules (e.g., server.py)
os.environ["IPFS_ADDRESS"] = IPFS_ADDRESS

# Now connect to IPFS (existing logic)
try:
    ipfs_client = ipfshttpclient.connect(IPFS_ADDRESS)
    ipfs_client.id()  # Test the connection
    logger.info(f"Connected to IPFS at {IPFS_ADDRESS}")
except Exception as e:
    logger.error(f"Failed to connect to IPFS: {e}")
    ipfs_client = None

# ======================
# 2. Security Utilities
# ======================
def verify_api_key(api_key: Optional[str] = Header(None, alias="X-API-Key")):
    """Verify the API key matches OliviaAI's key."""
    if not api_key or api_key != OLIVIA_AI_KEY:
        logger.warning(f"Unauthorized access attempt with key: {api_key[:8] if api_key else 'None'}...")
        raise HTTPException(status_code=403, detail="Invalid or missing API key")
    return api_key

def is_oliviaai(api_key: str) -> bool:
    """Check if the request is from OliviaAI."""
    return api_key == OLIVIA_AI_KEY

def verify_goblin_binary():
    """Verify the integrity of the Goblin binary."""
    if not EXPECTED_GOBLIN_HASH:
        return  # Skip if no hash is set
    try:
        with open(GOBLIN_PATH, "rb") as f:
            binary = f.read()
        actual_hash = hashlib.sha256(binary).hexdigest()
        if actual_hash != EXPECTED_GOBLIN_HASH:
            logger.error(f"Goblin binary tampered! Expected {EXPECTED_GOBLIN_HASH}, got {actual_hash}")
            raise RuntimeError("Goblin binary integrity check failed")
    except FileNotFoundError:
        logger.error(f"Goblin binary not found at {GOBLIN_PATH}")
        raise RuntimeError(f"Goblin binary not found at {GOBLIN_PATH}")

def secure_filename(filename: str) -> str:
    """Sanitize filenames to prevent path traversal."""
    return os.path.basename(filename)

def validate_file_type(filepath: str) -> bool:
    """Validate file type using magic numbers."""
    try:
        mime = magic.from_file(filepath, mime=True)
        return mime in [
            "application/x-executable",
            "application/x-msdownload",
            "application/octet-stream",
            "application/x-dosexec",
            "application/x-mach-binary",
        ]
    except Exception:
        return False

def run_goblin_safely(filepath: str, timeout: int = 30) -> Dict[str, Any]:
    """Run Goblin in a secure, isolated subprocess."""
    try:
        result = subprocess.run(
            [GOBLIN_PATH, filepath],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd="/tmp",
            env={},
            preexec_fn=os.setsid,
        )
        if result.returncode != 0:
            logger.error(f"Goblin failed for {filepath}: {result.stderr}")
            raise RuntimeError(f"Goblin error: {result.stderr}")
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        logger.error(f"Goblin timeout for {filepath}")
        raise RuntimeError("Goblin execution timed out")
    except Exception as e:
        logger.error(f"Goblin error for {filepath}: {e}")
        raise RuntimeError(f"Goblin failed: {e}")

# ======================
# 3. Shrinkwrap.NET Utilities (Replaces IPFS + Filecoin)
# ======================
def shrinkwrap_add(data: bytes) -> str:
    """Store data in Shrinkwrap.NET and return CID."""
    try:
        import requests
        headers = {"Authorization": f"Bearer {SHRINKWRAP_SECRET}"}
        response = requests.post(
            f"{SHRINKWRAP_API}/add",
            files={"file": data},
            headers=headers,
            timeout=30
        )
        if response.status_code != 200:
            raise RuntimeError(f"Shrinkwrap add failed: {response.text}")
        return response.json().get("cid")
    except Exception as e:
        logger.error(f"Shrinkwrap add error: {e}")
        raise RuntimeError(f"Shrinkwrap error: {e}")

def shrinkwrap_pin(cid: str) -> bool:
    """Pin a CID in Shrinkwrap.NET."""
    try:
        import requests
        headers = {"Authorization": f"Bearer {SHRINKWRAP_SECRET}"}
        response = requests.post(
            f"{SHRINKWRAP_API}/pin/{cid}",
            headers=headers,
            timeout=30
        )
        return response.status_code == 200
    except Exception as e:
        logger.error(f"Shrinkwrap pin error: {e}")
        return False

def shrinkwrap_cat(cid: str) -> bytes:
    """Retrieve data from Shrinkwrap.NET by CID."""
    try:
        import requests
        headers = {"Authorization": f"Bearer {SHRINKWRAP_SECRET}"}
        response = requests.get(
            f"{SHRINKWRAP_API}/cat/{cid}",
            headers=headers,
            timeout=30
        )
        if response.status_code != 200:
            raise RuntimeError(f"Shrinkwrap cat failed: {response.text}")
        return response.content
    except Exception as e:
        logger.error(f"Shrinkwrap cat error: {e}")
        raise RuntimeError(f"Shrinkwrap error: {e}")

# ======================
# 4. XEM (Symbol) Blockchain Utilities
# ======================
def get_symbol_repository():
    """Initialize Symbol blockchain repository."""
    from symbolchain import RepositoryFactory, Network
    if XEM_NETWORK == "mainnet":
        network = Network.MAINNET
    else:
        network = Network.TESTNET
    return RepositoryFactory.createRepository(network)

def get_symbol_account():
    """Get the Symbol account from private key."""
    repo = get_symbol_repository()
    from symbolchain.Core.KeyPair import KeyPair
    key_pair = KeyPair(XEM_PRIVATE_KEY)
    return repo.accountFromPrivateKey(key_pair)

def create_mosaic(name: str, supply: int = 1, metadata: str = "") -> str:
    """Create a new mosaic on Symbol blockchain."""
    repo = get_symbol_repository()
    account = get_symbol_account()
    from symbolchain.Symbol.Models.Mosaic import MosaicDefinitionTransaction, MosaicSupplyChangeTransaction, MosaicSupplyChangeAction
    from symbolchain.Symbol.Models.Transaction import Deadline
    from symbolchain.Core.CryptoTypes import PublicKey

    # Create mosaic definition transaction
    mosaic_definition = MosaicDefinitionTransaction(
        signer=account.public_key,
        nonce=repo.createNonce(account),
        mosaic_id=None,  # Auto-generated
        flags=0x01 | 0x02,  # Transferable + Supply Mutable
        divisibility=0,
        duration=None,  # Permanent
        metadata=metadata.encode("utf-8")
    )

    # Create mosaic supply change transaction
    mosaic_supply_change = MosaicSupplyChangeTransaction(
        signer=account.public_key,
        nonce=repo.createNonce(account),
        mosaic_id=mosaic_definition.mosaic_id,
        direction=MosaicSupplyChangeAction.INCREASE,
        delta=supply
    )

    # Sign and announce transactions
    signed_definition = account.signTransaction(mosaic_definition)
    signed_supply_change = account.signTransaction(mosaic_supply_change)

    repo.transactionRepository.announce(signed_definition)
    repo.transactionRepository.announce(signed_supply_change)

    return str(mosaic_definition.mosaic_id)

def create_nft_mosaic(ipfs_cid: str, metadata: Dict[str, Any]) -> str:
    """Create an NFT mosaic linked to a Shrinkwrap.NET CID."""
    metadata_str = json.dumps({
        **metadata,
        "shrinkwrap_cid": ipfs_cid,
        "type": "NFT",
        "created_at": datetime.utcnow().isoformat(),
        "satellite_id": SATELLITE_ID
    })
    return create_mosaic(
        name=f"NFT_{ipfs_cid[:8]}",
        supply=1,
        metadata=metadata_str
    )

def create_derivative_mosaic(
    original_mosaic_id: str,
    shrinkwrap_cid: str,
    metadata: Dict[str, Any],
    royalty_split: Dict[str, int] = None
) -> str:
    """Create a derivative mosaic linked to an original NFT."""
    metadata_str = json.dumps({
        **metadata,
        "shrinkwrap_cid": shrinkwrap_cid,
        "type": "derivative",
        "derivative_of": original_mosaic_id,
        "royalty_split": royalty_split or {},
        "created_at": datetime.utcnow().isoformat(),
        "satellite_id": SATELLITE_ID
    })
    return create_mosaic(
        name=f"DERIV_{shrinkwrap_cid[:8]}",
        supply=1,
        metadata=metadata_str
    )

def get_mosaic_metadata(mosaic_id: str) -> Dict[str, Any]:
    """Retrieve metadata for a mosaic."""
    repo = get_symbol_repository()
    mosaic_info = repo.mosaicRepository.getMosaic(mosaic_id)
    if not mosaic_info:
        raise HTTPException(status_code=404, detail="Mosaic not found")
    try:
        return json.loads(mosaic_info.metadata.decode("utf-8"))
    except Exception:
        return {"raw_metadata": mosaic_info.metadata.decode("utf-8")}

# ======================
# 5. Initialize FastAPI + CORS + SlowAPI
# ======================



from server import app as server_app  # Import the FastAPI app from server.py

# Create the main app (satellite_server.py)
app = FastAPI(title="Mirrorblade Satellites")


# Rate Limiter
limiter = Limiter(key_func=lambda request: f"{get_remote_address(request)}-{request.headers.get('X-API-Key', 'anon')}")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, lambda r, e: JSONResponse(
    status_code=429,
    content={"ok": False, "error": "Rate limit exceeded", "limit": str(e.detail)}
))
app.add_middleware(SlowAPIMiddleware)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://tgdk-io-b01029.fly.dev", "https://olivia-ai.fly.dev", "http://localhost:8080"],
    allow_credentials=True,
    allow_methods=["POST", "GET", "PUT", "DELETE"],
    allow_headers=["X-API-Key", "Content-Type", "X-TGDK-Anon-Id", "X-Fingerprint"],
)

# ======================
# 6. Mirrorblade + Shrinkwrap.NET + PostgreSQL + XEM
# ======================
MIRRORBLADE_DB_POOL = None

if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
async def root():
    if os.path.exists("index.html"):
        return FileResponse("index.html")
    return {"status": "satellite online", "port": 8080}

@app.get("/health")
async def health():
    return {"status": "ok"}

# Initialize Mirrorblade blockchain (fallback if mirrorblade_python not available)
try:
    from mirrorblade_python import Blockchain
    blockchain = Blockchain(node_id=SATELLITE_ID, db_path="/data/mirrorblade_db")
except Exception as e:
    blockchain = None
    logger.warning(f"mirrorblade_python not available: {e}. Using PostgreSQL + XEM only.")

# PostgreSQL connection pool
async def get_pool():
    global MIRRORBLADE_DB_POOL
    if not MIRRORBLADE_DB_POOL:
        if not DATABASE_URL:
            raise RuntimeError("DATABASE_URL not set")
        MIRRORBLADE_DB_POOL = await asyncpg.create_pool(
            DATABASE_URL,
            min_size=1,
            max_size=10
        )
        async with MIRRORBLADE_DB_POOL.acquire() as conn:
            # Create tables if they don't exist
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mirrorblade_users (
                    id TEXT PRIMARY KEY,
                    anon_id TEXT UNIQUE NOT NULL,
                    ip TEXT, user_agent TEXT, fingerprint TEXT, referer TEXT,
                    country TEXT, city TEXT, region TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    last_seen TIMESTAMPTZ DEFAULT NOW(),
                    request_count INT DEFAULT 1,
                    tier TEXT DEFAULT 'free',
                    is_subscriber BOOLEAN DEFAULT FALSE,
                    details JSONB DEFAULT '{}'::jsonb,
                    satellite_region TEXT,
                    xem_address TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_mirrorblade_ip ON mirrorblade_users(ip);
                CREATE INDEX IF NOT EXISTS idx_mirrorblade_anon ON mirrorblade_users(anon_id);
                CREATE INDEX IF NOT EXISTS idx_mirrorblade_xem ON mirrorblade_users(xem_address);
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS binaries (
                    id SERIAL PRIMARY KEY,
                    binary_hash TEXT UNIQUE NOT NULL,
                    shrinkwrap_cid TEXT,
                    metadata TEXT NOT NULL,
                    parsed_type TEXT NOT NULL,
                    satellite_id TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    timestamp TIMESTAMPTZ DEFAULT NOW(),
                    mosaic_id TEXT,
                    is_nft BOOLEAN DEFAULT FALSE,
                    derivative_of TEXT,
                    royalty_split JSONB DEFAULT '{}'::jsonb
                );
                CREATE INDEX IF NOT EXISTS idx_binary_hash ON binaries(binary_hash);
                CREATE INDEX IF NOT EXISTS idx_binary_mosaic ON binaries(mosaic_id);
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS marketplace_collaborations (
                    id SERIAL PRIMARY KEY,
                    nft_mosaic_id TEXT NOT NULL,
                    collaborator_xem_address TEXT NOT NULL,
                    royalty_percentage INT NOT NULL,
                    role TEXT NOT NULL,
                    joined_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(nft_mosaic_id, collaborator_xem_address)
                );
                CREATE INDEX IF NOT EXISTS idx_collab_nft ON marketplace_collaborations(nft_mosaic_id);
            """)
    return MIRRORBLADE_DB_POOL

# ======================
# 7. Utility Functions
# ======================
def generate_anon_id(ip: str, ua: str, fp: str = "") -> str:
    """Generate a unique anonymous ID for tracking."""
    raw = f"{ip}|{ua}|{fp}|{uuid.uuid4().hex}".encode()
    return f"anon_{hashlib.sha256(raw).hexdigest()[:16]}_{uuid.uuid4().hex[:8]}"

def generate_xem_address() -> str:
    """Generate a new XEM (Symbol) address."""
    repo = get_symbol_repository()
    from symbolchain.Core.KeyPair import KeyPair
    key_pair = KeyPair()
    return repo.accountFromPrivateKey(key_pair).address

# ======================
# 8. Middleware: Mirrorblade Tracking + XEM Address
# ======================
@app.middleware("http")
async def mirrorblade_middleware(request: Request, call_next):
    """Track requests, assign anonymous IDs, and XEM addresses."""
    if request.url.path.startswith("/static") or request.url.path in ["/favicon.ico", "/health"]:
        return await call_next(request)

    try:
        ip = request.headers.get('x-forwarded-for', '').split(',')[0].strip() or request.client.host if request.client else 'unknown'
        ua = request.headers.get('user-agent', 'unknown')
        fp = request.headers.get('x-fingerprint', '') or request.headers.get('sec-ch-ua', '')
        referer = request.headers.get('referer', '')
        country = request.headers.get('cf-ipcountry', '') or request.headers.get('x-country', '')
        existing_anon_id = request.cookies.get('tgdk_anon_id') or request.headers.get('x-tgdk-anon-id')
        xem_address = request.headers.get('x-xem-address')

        anon_id = existing_anon_id if existing_anon_id and existing_anon_id != "anon" else generate_anon_id(ip, ua, fp)
        if not xem_address:
            xem_address = generate_xem_address()

        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO mirrorblade_users (
                    id, anon_id, ip, user_agent, fingerprint, referer, country, details, satellite_region, last_seen, request_count, xem_address
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, NOW(), 1, $10)
                ON CONFLICT (anon_id) DO UPDATE SET
                    last_seen = NOW(),
                    request_count = mirrorblade_users.request_count + 1,
                    ip = EXCLUDED.ip,
                    details = EXCLUDED.details,
                    xem_address = EXCLUDED.xem_address
            """, str(uuid.uuid4()), anon_id, ip, ua, fp, referer, country, json.dumps({
                "path": str(request.url.path),
                "method": request.method
            }), FLY_REGION, xem_address)

        response = await call_next(request)
        response.set_cookie(
            key="tgdk_anon_id",
            value=anon_id,
            max_age=60 * 60 * 24 * 365,  # 1 year
            httponly=False,
            samesite="lax"
        )
        response.headers["x-mirrorblade-id"] = anon_id[:8] + "..."
        response.headers["x-xem-address"] = xem_address
        return response
    except Exception as e:
        logger.error(f"Mirrorblade middleware error: {e}")
        return await call_next(request)

# ======================
# 9. Endpoints
# ======================
@app.get("/health")
async def health_check():
    """Health check endpoint (no auth required)."""
    try:
        pool = await get_pool()
        await pool.fetch("SELECT 1")  # Test PostgreSQL connection
        postgres_healthy = True
    except Exception as e:
        postgres_healthy = False
        logger.error(f"PostgreSQL health check failed: {e}")

    return JSONResponse(content={
        "status": "healthy" if postgres_healthy else "degraded",
        "satellite_id": SATELLITE_ID,
        "goblin_path": GOBLIN_PATH,
        "goblin_exists": os.path.exists(GOBLIN_PATH),
        "region": FLY_REGION,
        "blockchain_blocks": len(blockchain.chain) if blockchain else 0,
        "shrinkwrap_connected": True,  # Assume connected if no errors
        "xem_connected": True,  # Assume connected if no errors
        "postgres": postgres_healthy,
    })

@app.post("/track")
@limiter.limit("100/minute")
async def track(request: Request):
    """Track a user request and return their anonymous ID and XEM address."""
    body = await request.json() if request.headers.get('content-type', '').startswith('application/json') else {}
    anon_id = body.get('anon_id') or request.cookies.get('tgdk_anon_id') or request.headers.get('x-tgdk-anon-id')
    xem_address = body.get('xem_address') or request.headers.get('x-xem-address')

    if not anon_id or anon_id == "anon":
        ip = request.headers.get('x-forwarded-for', '').split(',')[0].strip() or request.client.host
        ua = request.headers.get('user-agent', '')
        anon_id = generate_anon_id(ip, ua, "")
    if not xem_address:
        xem_address = generate_xem_address()

    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM mirrorblade_users WHERE anon_id = $1", anon_id)
        return JSONResponse(content={
            "ok": True,
            "anon_id": anon_id,
            "xem_address": xem_address,
            "user": dict(row) if row else None,
            "region": FLY_REGION
        })

@app.get("/resolve/{anon_id}")
@limiter.limit("100/minute")
async def resolve(anon_id: str, request: Request):
    """Resolve an anonymous ID to user details."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM mirrorblade_users WHERE anon_id = $1", anon_id)
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        return JSONResponse(content={"ok": True, "user": dict(row)})

@app.post("/parse_binary")
@limiter.limit("10/minute")
async def parse_binary(
    request: Request,
    file: UploadFile = File(...),
    api_key: Optional[str] = Depends(verify_api_key),
    is_nft: bool = Query(False),
    derivative_of: Optional[str] = Query(None),
    royalty_split: Optional[str] = Query(None)
):
    """Parse a binary file using Goblin, store on Shrinkwrap.NET, and optionally create an NFT or derivative."""
    max_size = 50 * 1024 * 1024 if is_oliviaai(api_key) else 10 * 1024 * 1024
    if file.size and file.size > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"File too large (max {max_size // (1024 * 1024)}MB)"
        )

    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as tmp:
        try:
            contents = await file.read()
            tmp.write(contents)
            tmp.flush()
            tmp_path = tmp.name

            if not validate_file_type(tmp_path):
                raise HTTPException(status_code=400, detail="Invalid file type")

            goblin_result = run_goblin_safely(tmp_path)
            parsed_type = goblin_result.get("type", "Unknown")

            # Store in Shrinkwrap.NET
            shrinkwrap_cid = shrinkwrap_add(contents)
            shrinkwrap_pin(shrinkwrap_cid)  # Ensure it's pinned

            # Create NFT or Derivative on XEM
            mosaic_id = None
            if is_nft or derivative_of:
                metadata = {
                    "original_filename": secure_filename(file.filename),
                    "parsed_type": parsed_type,
                    "satellite_id": SATELLITE_ID,
                    "goblin_result": goblin_result,
                    "shrinkwrap_cid": shrinkwrap_cid
                }
                if is_nft:
                    mosaic_id = create_nft_mosaic(shrinkwrap_cid, metadata)
                elif derivative_of:
                    royalty_split_dict = json.loads(royalty_split) if royalty_split else {}
                    mosaic_id = create_derivative_mosaic(
                        derivative_of,
                        shrinkwrap_cid,
                        metadata,
                        royalty_split_dict
                    )

            # Store in PostgreSQL
            pool = await get_pool()
            async with pool.acquire() as conn:
                binary_hash = hashlib.sha256(contents).hexdigest()
                await conn.execute("""
                    INSERT INTO binaries (
                        binary_hash, shrinkwrap_cid, metadata, parsed_type, satellite_id, original_filename, mosaic_id, is_nft, derivative_of, royalty_split
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb)
                    ON CONFLICT (binary_hash) DO UPDATE SET
                        shrinkwrap_cid = EXCLUDED.shrinkwrap_cid,
                        metadata = EXCLUDED.metadata,
                        parsed_type = EXCLUDED.parsed_type,
                        mosaic_id = EXCLUDED.mosaic_id,
                        is_nft = EXCLUDED.is_nft,
                        derivative_of = EXCLUDED.derivative_of,
                        royalty_split = EXCLUDED.royalty_split
                """, binary_hash, shrinkwrap_cid, json.dumps({
                    "goblin_result": goblin_result,
                    "parsed_type": parsed_type,
                    "satellite_id": SATELLITE_ID
                }), parsed_type, SATELLITE_ID, secure_filename(file.filename), mosaic_id, is_nft, derivative_of, royalty_split)

            return JSONResponse(content={
                "binary_hash": binary_hash,
                "shrinkwrap_cid": shrinkwrap_cid,
                "parsed_type": parsed_type,
                "mosaic_id": mosaic_id,
                "is_nft": is_nft,
                "derivative_of": derivative_of
            })
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

@app.get("/binaries/{binary_hash}")
@limiter.limit("20/minute")
async def get_binary(
    request: Request,
    binary_hash: str,
    api_key: Optional[str] = Depends(verify_api_key)
):
    """Retrieve a binary by its hash from Shrinkwrap.NET."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT shrinkwrap_cid, satellite_id, original_filename, mosaic_id, is_nft, derivative_of
            FROM binaries
            WHERE binary_hash = $1
        """, binary_hash)
        if not row:
            raise HTTPException(status_code=404, detail="Binary not found")

        shrinkwrap_cid, satellite_id, original_filename, mosaic_id, is_nft, derivative_of = (
            row["shrinkwrap_cid"], row["satellite_id"], row["original_filename"],
            row["mosaic_id"], row["is_nft"], row["derivative_of"]
        )

        if blockchain:
            binary = blockchain.get_binary(binary_hash)
            if binary:
                return JSONResponse(content={
                    "binary": binary.decode("utf-8", errors="ignore"),
                    "source": "local",
                    "filename": original_filename,
                    "mosaic_id": mosaic_id,
                    "is_nft": is_nft,
                    "derivative_of": derivative_of
                })

        if shrinkwrap_cid:
            try:
                binary = shrinkwrap_cat(shrinkwrap_cid)
                return JSONResponse(content={
                    "binary": binary.decode("utf-8", errors="ignore"),
                    "source": "shrinkwrap",
                    "filename": original_filename,
                    "mosaic_id": mosaic_id,
                    "is_nft": is_nft,
                    "derivative_of": derivative_of
                })
            except Exception as e:
                logger.error(f"Shrinkwrap cat failed: {e}")

        raise HTTPException(status_code=500, detail="Failed to retrieve binary")

@app.post("/nft/collaborate")
@limiter.limit("5/minute")
async def collaborate_on_nft(
    request: Request,
    nft_mosaic_id: str = Query(...),
    collaborator_xem_address: str = Query(...),
    royalty_percentage: int = Query(..., gt=0, lt=100),
    role: str = Query(...),
    api_key: Optional[str] = Depends(verify_api_key)
):
    """Add a collaborator to an NFT with a royalty split."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        # Verify NFT exists
        nft_row = await conn.fetchrow("""
            SELECT mosaic_id FROM binaries
            WHERE mosaic_id = $1 AND is_nft = TRUE
        """, nft_mosaic_id)
        if not nft_row:
            raise HTTPException(status_code=404, detail="NFT not found")

        # Add collaboration
        await conn.execute("""
            INSERT INTO marketplace_collaborations (
                nft_mosaic_id, collaborator_xem_address, royalty_percentage, role
            )
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (nft_mosaic_id, collaborator_xem_address) DO UPDATE SET
                royalty_percentage = EXCLUDED.royalty_percentage,
                role = EXCLUDED.role
        """, nft_mosaic_id, collaborator_xem_address, royalty_percentage, role)

        return JSONResponse(content={
            "ok": True,
            "nft_mosaic_id": nft_mosaic_id,
            "collaborator": collaborator_xem_address,
            "royalty_percentage": royalty_percentage,
            "role": role
        })

@app.get("/nft/{mosaic_id}/collaborators")
@limiter.limit("10/minute")
async def get_nft_collaborators(
    request: Request,
    mosaic_id: str,
    api_key: Optional[str] = Depends(verify_api_key)
):
    """Get all collaborators for an NFT."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT collaborator_xem_address, royalty_percentage, role, joined_at
            FROM marketplace_collaborations
            WHERE nft_mosaic_id = $1
        """, mosaic_id)
        return JSONResponse(content={
            "ok": True,
            "mosaic_id": mosaic_id,
            "collaborators": [dict(row) for row in rows]
        })

@app.get("/nft/{mosaic_id}/metadata")
@limiter.limit("10/minute")
async def get_nft_metadata(
    request: Request,
    mosaic_id: str,
    api_key: Optional[str] = Depends(verify_api_key)
):
    """Get metadata for an NFT mosaic."""
    try:
        metadata = get_mosaic_metadata(mosaic_id)
        return JSONResponse(content={
            "ok": True,
            "mosaic_id": mosaic_id,
            "metadata": metadata
        })
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))

@app.get("/logs")
@limiter.limit("10/minute")
async def get_logs(request: Request, api_key: Optional[str] = Depends(verify_api_key)):
    """Fetch the last 10,000 lines of logs."""
    try:
        with open("satellite_server.log", "r") as f:
            return JSONResponse(content={"logs": f.read()[-10000:]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ======================
# 10. Startup/Shutdown
# ======================
@app.on_event("startup")
async def startup_event():
    """Initialize the satellite on startup."""
    logger.info(f"Starting satellite {SATELLITE_ID}")
    verify_goblin_binary()
    if blockchain:
        blockchain._load_blockchain()

@app.on_event("shutdown")
async def shutdown_event():
    """Clean up on shutdown."""
    logger.info(f"Shutting down satellite {SATELLITE_ID}")
    if blockchain:
        blockchain.save_blockchain()

# ======================
# 11. Run the Server
# ======================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
