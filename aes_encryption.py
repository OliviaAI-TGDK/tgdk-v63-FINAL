import os
import base64
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from Crypto.Random import get_random_bytes
from Crypto.Hash import HMAC, SHA256

# Placeholder for keys (lazy-loaded)
_AES_KEY = None
_HMAC_KEY = None

def get_aes_key():
    """Lazily load the AES key from environment variables."""
    global _AES_KEY
    if _AES_KEY is None:
        key_hex = os.environ.get("AES_ENCRYPTION_KEY")
        if not key_hex:
            raise ValueError("AES_ENCRYPTION_KEY environment variable is not set.")
        _AES_KEY = bytes.fromhex(key_hex)
    return _AES_KEY

def get_hmac_key():
    """Lazily load the HMAC key from environment variables."""
    global _HMAC_KEY
    if _HMAC_KEY is None:
        key_hex = os.environ.get("AES_HMAC_KEY")
        if not key_hex:
            raise ValueError("AES_HMAC_KEY environment variable is not set.")
        _HMAC_KEY = bytes.fromhex(key_hex)
    return _HMAC_KEY

def encrypt_payload(payload: str) -> str:
    iv = get_random_bytes(16)
    cipher = AES.new(get_aes_key(), AES.MODE_CBC, iv)
    padded_data = pad(payload.encode(), AES.block_size)
    ciphertext = cipher.encrypt(padded_data)
    hmac = HMAC.new(get_hmac_key(), digestmod=SHA256)
    hmac.update(iv + ciphertext)
    return base64.b64encode(iv + ciphertext + hmac.digest()).decode()

def decrypt_payload(encrypted: str) -> str:
    data = base64.b64decode(encrypted)
    iv, ciphertext, hmac_received = data[:16], data[16:-32], data[-32:]
    hmac = HMAC.new(get_hmac_key(), digestmod=SHA256)
    hmac.update(iv + ciphertext)
    hmac.verify(hmac_received)  # Raises ValueError if tampered
    cipher = AES.new(get_aes_key(), AES.MODE_CBC, iv)
    decrypted = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return decrypted.decode()
