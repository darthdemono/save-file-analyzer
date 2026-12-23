"""Unity Easy Save 3 files: AES-128-CBC with a password-derived key, then a near-JSON text."""
import ast, json, re

from lib.common import SaveError, blob


def text(path, password):
    """The first 16 bytes are the IV and the PBKDF2 salt."""
    data = blob(path)
    if len(data) < 32 or len(data) % 16:
        raise SaveError("not an encrypted Easy Save 3 file")
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    from cryptography.hazmat.primitives.hashes import SHA1  # hashlib.pbkdf2_hmac is missing in the browser
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    key = PBKDF2HMAC(algorithm=SHA1(), length=16, salt=data[:16], iterations=100).derive(password)
    d = Cipher(algorithms.AES(key), modes.CBC(data[:16])).decryptor()
    plain = d.update(data[16:]) + d.finalize()
    pad = plain[-1]
    if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
        raise SaveError("could not decrypt: wrong password or damaged file")
    return plain[:-pad].decode("utf-8", "replace")


def entries(body):
    """{key: value}. ES3 writes unquoted dictionary keys, so each top-level entry is parsed on its own."""
    body = body.replace("\r", "")
    out = {}
    heads = list(re.finditer(r'^\t"([^\n]*?)" : \{\n\t\t"__type" : "([^"]*)",\n\t\t"value" : ', body, re.M))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
        raw = body[m.end():end].strip().rstrip("}").rstrip(",").rstrip().rstrip("}").rstrip()
        kind = m[2]
        if "Dictionary" in kind:
            value = {int(k) if k.lstrip("-").isdigit() else k: int(v) for k, v in re.findall(r'"?(-?\w+)"?:(-?\d+)', raw)}
        else:
            try:
                value = json.loads(raw)
            except json.JSONDecodeError:
                try:
                    value = ast.literal_eval(raw)
                except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                    value = None
        out[m[1]] = value
    return out
