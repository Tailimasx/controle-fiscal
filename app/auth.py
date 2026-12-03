"""Hash e verificação de senhas (PBKDF2 da biblioteca padrão, sem dependências extras)."""
import hashlib
import hmac
import secrets

ITERACOES = 200_000


def _pbkdf2(senha: str, salt: bytes, iteracoes: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", senha.encode(), salt, iteracoes)


def hash_senha(senha: str) -> str:
    """Gera `pbkdf2$<iterações>$<salt_hex>$<hash_hex>`.

    O formato guarda as iterações e o salt junto do hash: assim dá para aumentar as
    iterações no futuro sem invalidar senhas antigas. O salt é aleatório por senha.
    """
    salt = secrets.token_bytes(16)
    return f"pbkdf2${ITERACOES}${salt.hex()}${_pbkdf2(senha, salt, ITERACOES).hex()}"


def verificar_senha(senha: str, hash_guardado: str) -> bool:
    try:
        _, iteracoes, salt_hex, hash_hex = hash_guardado.split("$")
        esperado = bytes.fromhex(hash_hex)
        calculado = _pbkdf2(senha, bytes.fromhex(salt_hex), int(iteracoes))
    except ValueError:  # hash malformado
        return False
    # compare_digest evita ataques de temporização (tempo de comparação constante)
    return hmac.compare_digest(calculado, esperado)
