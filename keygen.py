from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes
from Crypto.Util.Padding import pad, unpad
import base64
import os

# Generate a random 256-bit (32-byte) key
KEY = get_random_bytes(32)  # Store this securely (e.g., Fly.io secrets)
IV = get_random_bytes(16)   # Initialization Vector (can be random per encryption)

def encrypt(payload: str) -> str:
    """Encrypt a string using AES-256-CBC."""
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    padded_data = pad(payload.encode(), AES.block_size)
    encrypted = cipher.encrypt(padded_data)
    # Return IV + encrypted data (as base64 for easy storage)
    return base64.b64encode(IV + encrypted).decode()

def decrypt(encrypted_payload: str) -> str:
    """Decrypt a base64-encoded AES-256-CBC payload."""
    data = base64.b64decode(encrypted_payload)
    IV = data[:16]  # Extract IV from the first 16 bytes
    encrypted = data[16:]  # Extract encrypted data
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    decrypted = unpad(cipher.decrypt(encrypted), AES.block_size)
    return decrypted.decode()

# Example usage
payload = '{"data": "sensitive_info"}'
encrypted = encrypt(payload)
decrypted = decrypt(encrypted)

print(f"Encrypted: {encrypted}")
print(f"Decrypted: {decrypted}")
