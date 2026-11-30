"""Trading 212 (só leitura) -> data/t212.enc.json, CIFRADO.

O repositório é público: as posições nunca são gravadas nem impressas em claro.
Lê a chave de T212_API_KEY + T212_API_SECRET e cifra tudo com FINANCAS_PASSPHRASE
(PBKDF2-SHA256 -> AES-256-GCM, compatível com WebCrypto). Só o Finanças, no teu
navegador e com a frase-senha, consegue ler o ficheiro.
Nos registos aparecem apenas códigos HTTP e contagens, nunca valores."""
import base64, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

BASE = "https://live.trading212.com"
ITER = 310_000
OUT = "data/t212.enc.json"


def env(name):
    v = os.environ.get(name, "").strip()
    if not v:
        sys.exit(f"Falta o segredo {name} (Settings → Secrets and variables → Actions).")
    return v


KEY, SECRET, PASS = env("T212_API_KEY"), env("T212_API_SECRET"), env("FINANCAS_PASSPHRASE")
AUTH = "Basic " + base64.b64encode(f"{KEY}:{SECRET}".encode()).decode()


def get(path):
    """GET com novas tentativas no limite de pedidos (429). Nunca imprime o corpo."""
    url = path if path.startswith("http") else BASE + path
    for attempt in range(5):
        req = urllib.request.Request(url, headers={"Authorization": AUTH, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                time.sleep(int(e.headers.get("Retry-After") or 6) + 1)
                continue
            msg = {401: "chave/segredo errados ou chave da conta demo",
                   403: "a chave não tem esta permissão ligada"}.get(e.code, "erro")
            sys.exit(f"Trading 212 respondeu {e.code} em {urllib.parse.urlparse(url).path}: {msg}.")


def dividends(max_pages=20):
    """Histórico de dividendos (paginado, limite 20 pedidos/minuto)."""
    items, path = [], "/api/v0/equity/history/dividends?limit=50"
    for _ in range(max_pages):
        page = get(path)
        items += page.get("items", [])
        nxt = page.get("nextPagePath")
        if not nxt:
            break
        path = nxt if nxt.startswith("/") else "/" + nxt
        time.sleep(3.2)
    return items


def encrypt(obj):
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(PASS.encode())
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, separators=(",", ":")).encode(), None)
    b64 = lambda b: base64.b64encode(b).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITER, "alg": "AES-256-GCM",
            "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def main():
    summary = get("/api/v0/equity/account/summary")
    time.sleep(1.2)
    positions = get("/api/v0/equity/positions")
    time.sleep(1.2)
    divs = dividends()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {"asOf": now, "summary": summary, "positions": positions, "dividends": divs}
    out = encrypt(payload)
    out["updated"] = now  # só a hora fica visível
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f)
    print(f"OK: {len(positions)} posições e {len(divs)} dividendos cifrados em {OUT}.")


if __name__ == "__main__":
    main()
