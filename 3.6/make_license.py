# auth/make_license.py
import json, base64, argparse
from datetime import date
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

def canon(o: dict) -> bytes:
    # identica a quella usata in auth_gate.py
    return json.dumps(o, sort_keys=True, separators=(",", ":")).encode("utf-8")

def sign(private_pem_path: str, lic_no_sig: dict) -> dict:
    with open(private_pem_path, "rb") as f:
        priv = serialization.load_pem_private_key(f.read(), password=None)
    sig = priv.sign(canon(lic_no_sig), padding.PKCS1v15(), hashes.SHA256())
    lic = dict(lic_no_sig)
    lic["sig"] = base64.b64encode(sig).decode("ascii")
    return lic

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--id",   required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--exp",  required=True, help="YYYY-MM-DD")
    ap.add_argument("--key",  default="auth/private.pem")
    ap.add_argument("--out",  default="license.json")
    args = ap.parse_args()

    lic = {"id": args.id, "name": args.name, "exp": args.exp}
    lic = sign(args.key, lic)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(lic, f, ensure_ascii=False, indent=2)
    print("Creato:", args.out)
