from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives import hashes
import os
import numpy as np
from fire_turtle.tgdk_sword import TGDKSword, Vector
tgdk_sword = TGDKSword()

def transform_key_with_sword(key: bytes) -> bytes:
    """Transform a key using TGDK Sword with Dimfo and formula scaling."""
    # Convert key to a vector (e.g., split into chunks)
    components = list(key[:16])  # Use first 16 bytes for a 4D vector
    v = Vector(components)

    # Apply full TGDK Sword transformation
    transformed_v = tgdk_sword.apply_full_transformation(v)

    # Convert back to bytes
    transformed_key = bytes([int(round(x)) % 256 for x in transformed_v.components])
    return transformed_key + key[16:]  # Keep the rest of the key unchanged

def chacha20_encrypt(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    """Encrypt data using ChaCha20-Poly1305 with TGDK Sword key transformation."""
    if len(nonce) != 12:
        raise ValueError("ChaCha20-Poly1305 requires a 12-byte nonce")

    # Transform the key using TGDK Sword
    transformed_key = transform_key_with_sword(key)

    chacha = ChaCha20Poly1305(transformed_key)
    ciphertext = chacha.encrypt(nonce, plaintext, None)
    return ciphertext

def chacha20_encrypt(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    """Encrypt data using ChaCha20-Poly1305 (AEAD)."""
    if len(nonce) != 12:
        raise ValueError("ChaCha20-Poly1305 requires a 12-byte nonce")
    chacha = ChaCha20Poly1305(key)
    ciphertext = chacha.encrypt(nonce, plaintext, None)  # None for associated data
    return ciphertext

def chacha20_decrypt(key: bytes, nonce: bytes, ciphertext: bytes) -> bytes:
    """Decrypt data using ChaCha20-Poly1305 (AEAD)."""
    if len(nonce) != 12:
        raise ValueError("ChaCha20-Poly1305 requires a 12-byte nonce")
    chacha = ChaCha20Poly1305(key)
    plaintext = chacha.decrypt(nonce, ciphertext, None)
    return plaintext

def transform_key_orientation(key: bytes, orientation: str) -> bytes:
    """Apply orientation-specific transformation to the key."""
    if orientation == "lateral":
        return key
    elif orientation == "horizontal":
        return bytes([b ^ 0xAA for b in key])  # XOR mask
    elif orientation == "perpendicular":
        return key[::-1]  # Reverse bytes
    elif orientation == "rotated_45":
        return bytes([((b << 4) | (b >> 4)) & 0xFF for b in key])  # 4-bit rotation
    return key

def branch_and_rotate(hash_data: bytes, rotation_prime: int = 7) -> bytes:
    """Split hash into 3 branches and rotate each."""
    branch_size = len(hash_data) // 3
    branches = [
        hash_data[:branch_size],
        hash_data[branch_size:2 * branch_size],
        hash_data[2 * branch_size:]
    ]
    rotated_branches = [
        branch[-rotation_prime:] + branch[:-rotation_prime]  # Left rotate
        for branch in branches
    ]
    return b"".join(rotated_branches)

def unbranch_and_rotate(rotated_data: bytes, rotation_prime: int = 7) -> bytes:
    """Reverse the branch_and_rotate operation."""
    branch_size = len(rotated_data) // 3
    branches = [
        rotated_data[:branch_size],
        rotated_data[branch_size:2 * branch_size],
        rotated_data[2 * branch_size:]
    ]
    unrotated_branches = [
        branch[rotation_prime:] + branch[:rotation_prime]  # Right rotate
        for branch in branches
    ]
    return b"".join(unrotated_branches)

def helios_net_encrypt(plaintext: bytes, base_key: bytes) -> bytes:
    """Encrypt plaintext using 4 orientation passes + branch-and-rotate."""
    nonce = os.urandom(12)  # ChaCha20-Poly1305 requires 12-byte nonce
    current_data = plaintext
    orientations = ["lateral", "horizontal", "perpendicular", "rotated_45"]

    for orientation in orientations:
        transformed_key = transform_key_orientation(base_key, orientation)
        current_data = chacha20_encrypt(transformed_key, nonce, current_data)
        for _ in range(3):
            current_data = branch_and_rotate(current_data)

    return nonce + current_data  # Prepend nonce for decryption

def helios_net_decrypt(ciphertext_with_nonce: bytes, base_key: bytes) -> bytes:
    """Decrypt data encrypted with helios_net_encrypt."""
    nonce = ciphertext_with_nonce[:12]
    ciphertext = ciphertext_with_nonce[12:]
    current_data = ciphertext
    orientations = ["rotated_45", "perpendicular", "horizontal", "lateral"]  # Reverse order

    for orientation in orientations:
        for _ in range(3):
            current_data = unbranch_and_rotate(current_data)
        transformed_key = transform_key_orientation(base_key, orientation)
        current_data = chacha20_decrypt(transformed_key, nonce, current_data)

    return current_data
