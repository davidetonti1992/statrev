# gen_keys.py
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

Path("auth").mkdir(exist_ok=True)
priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
Path("auth/private.pem").write_bytes(
    priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
)
Path("auth/public.pem").write_bytes(
    priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
)
print("OK: creati auth/private.pem e auth/public.pem")
