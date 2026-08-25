import os
import base64
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from Crypto.Random import get_random_bytes
from Crypto.Hash import HMAC, SHA256

# Load keys from Fly.io secrets
AES_KEY = bytes.fromhex(os.environ["PAYLOAD_ENCRYPTION_KEY"])
HMAC_KEY = bytes.fromhex(os.environ["AES_HMAC_KEY"])

def encrypt_payload(payload: str) -> str:
    """Encrypt a payload using AES-256-CBC + HMAC-SHA256."""
    iv = get_random_bytes(16)  # 16 bytes for AES-CBC
    cipher = AES.new(AES_KEY, AES.MODE_CBC, iv)
    padded_data = pad(payload.encode("utf-8"), AES.block_size)
    ciphertext = cipher.encrypt(padded_data)

    # Compute HMAC for integrity
    hmac = HMAC.new(HMAC_KEY, digestmod=SHA256)
    hmac.update(iv + ciphertext)
    hmac_digest = hmac.digest()

    # Combine IV + ciphertext + HMAC and encode as base64
    encrypted_data = iv + ciphertext + hmac_digest
    return base64.b64encode(encrypted_data).decode("utf-8")

def decrypt_payload(encrypted_payload: str) -> str:
    """Decrypt a base64-encoded payload (IV + ciphertext + HMAC)."""
    encrypted_data = base64.b64decode(encrypted_payload)

    # Extract IV (16 bytes), ciphertext (variable), and HMAC (32 bytes)
    iv = encrypted_data[:16]
    ciphertext = encrypted_data[16:-32]
    received_hmac = encrypted_data[-32:]

    # Verify HMAC
    hmac = HMAC.new(HMAC_KEY, digestmod=SHA256)
    hmac.update(iv + ciphertext)
    try:
        hmac.verify(received_hmac)
    except ValueError:
        raise ValueError("HMAC verification failed! Payload may have been tampered with.")

    # Decrypt with AES-256-CBC
    cipher = AES.new(AES_KEY, AES.MODE_CBC, iv)
    decrypted_padded = cipher.decrypt(ciphertext)
    decrypted = unpad(decrypted_padded, AES.block_size)
    return decrypted.decode("utf-8")
