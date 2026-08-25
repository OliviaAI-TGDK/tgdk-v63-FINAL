import os
from aes_encryption import encrypt_payload, decrypt_payload

# Set the keys in the environment (for local testing)
os.environ["PAYLOAD_ENCRYPTION_KEY"] = "QoQ..."  # Replace with your actual key
os.environ["AES_HMAC_KEY"] = "a1b2c3d4e5f678901234567890abcdef"  # Replace with your actual HMAC key

# Test encryption/decryption
payload = '{"data": "sensitive_info", "model": "mistral-7b"}'
encrypted = encrypt_payload(payload)
decrypted = decrypt_payload(encrypted)

print(f"Original: {payload}")
print(f"Encrypted: {encrypted[:50]}...")  # Truncated for readability
print(f"Decrypted: {decrypted}")
