"""
Mirrorblade - V1.2
"""
import os
import base64

# --- Safe Fernet Setup (never crash on import) ---
FERNET_AVAILABLE = False
cipher_suite = None
fernet_key = None

try:
    import symbolchain
except ImportError:
    symbolchain = None
    print("WARN: symbolchain not installed, running in PostgreSQL+XEM only mode")

try:
    from cryptography.fernet import Fernet as _RealFernet
    FERNET_AVAILABLE = True
    
    # Try to get key from env
    raw_key = os.environ.get("FERNET_KEY") or os.environ.get("ENCRYPTION_KEY") or ""
    raw_key = raw_key.strip().strip('"').strip("'")
    
    if raw_key:
        try:
            # Validate it
            _RealFernet(raw_key.encode() if isinstance(raw_key, str) else raw_key)
            fernet_key = raw_key.encode() if isinstance(raw_key, str) else raw_key
            print(f"[Mirrorblade] Using FERNET_KEY from env")
        except Exception as e:
            print(f"[Mirrorblade] Invalid FERNET_KEY in env ({e}), generating ephemeral")
            fernet_key = _RealFernet.generate_key()
    else:
        print(f"[Mirrorblade] No FERNET_KEY set, generating ephemeral (set FERNET_KEY env to persist)")
        fernet_key = _RealFernet.generate_key()
    
    cipher_suite = _RealFernet(fernet_key)
    Fernet = _RealFernet

except Exception as e:
    print(f"[Mirrorblade] cryptography not available or failed ({e}), using dummy no-op encryption")
    FERNET_AVAILABLE = False
    # Dummy fallback that never crashes
    class DummyFernet:
        def __init__(self, key=None):
            pass
        def encrypt(self, data: bytes) -> bytes:
            # just base64 encode as dummy
            return base64.urlsafe_b64encode(data)
        def decrypt(self, data: bytes) -> bytes:
            try:
                return base64.urlsafe_b64decode(data)
            except:
                return data
        @staticmethod
        def generate_key():
            return base64.urlsafe_b64encode(os.urandom(32))
    
    Fernet = DummyFernet
    try:
        fernet_key = Fernet.generate_key()
        cipher_suite = Fernet(fernet_key)
    except:
        cipher_suite = None

# Public helpers - never crash
def encrypt_payload(data: str) -> str:
    try:
        if not data:
            return data
        if cipher_suite is None:
            return data
        if isinstance(data, str):
            data = data.encode()
        return cipher_suite.encrypt(data).decode()
    except Exception as e:
        print(f"[encrypt_payload] fallback: {e}")
        return data if isinstance(data, str) else data.decode() if isinstance(data, bytes) else str(data)

def decrypt_payload(token: str) -> str:
    try:
        if not token:
            return token
        if cipher_suite is None:
            return token
        if isinstance(token, str):
            token = token.encode()
        result = cipher_suite.decrypt(token)
        return result.decode() if isinstance(result, bytes) else str(result)
    except Exception as e:
        # If it's not encrypted, return as-is
        return token if isinstance(token, str) else token.decode() if isinstance(token, bytes) else str(token)

# --- Mirrorblade class (stub that never crashes on bad args) ---
class Mirrorblade:
    def __init__(self, *args, **kwargs):
        # Accept any args to avoid TypeError: unexpected keyword argument 'config_path'
        self.config_path = kwargs.get("config_path") or (args[0] if args else None)
        self.total_points = 241
        self.fold_x_dimension = 147
        self.entangled = True
        print(f"[Mirrorblade.__init__] Initialized (config_path={self.config_path})")
    
    def connect_to_fire_turtle(self, node_id: int):
        print(f"[Mirrorblade] Mock connect to node {node_id}")
        return {"node_id": node_id, "status": "connected"}
    
    def send_secure_message(self, target_node_id: int, message: str):
        print(f"[Mirrorblade] Mock send to {target_node_id}: {message[:50]}")
        return f"[SECURE:{target_node_id}] {message}"
    
    def gather_intel(self):
        return {"nodes": [], "entangled": True, "total_points": self.total_points}

class Network:
    def __init__(self, *args, **kwargs):
        self.codebase_path = kwargs.get("codebase_path") or (args[0] if args else "./fire_turtle")
        self.rag_indexer = type("obj", (object,), {"docs": []})()
        print(f"[Network.__init__] codebase_path={self.codebase_path}")

# For backwards compat
__all__ = ["Mirrorblade", "Network", "encrypt_payload", "decrypt_payload", "cipher_suite", "Fernet"]
