from cryptography.fernet import Fernet

key = b'KKYIXjtIQd9sp8fAUq-XhC9fh_xiECIKb0EUSPNChDQ='
f = Fernet(key)

token = f.encrypt(b"hello blackcell")
print(f"Encrypted: {token.decode()}")
print(f"Decrypted: {f.decrypt(token).decode()}")
print(f"Key: {key.decode()}")
