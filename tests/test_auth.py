from app.auth import hash_senha, verificar_senha


def test_hash_e_verificacao():
    assert verificar_senha("x", hash_senha("x")) and not verificar_senha("y", hash_senha("x"))


def test_hash_tem_formato_e_salt_aleatorio():
    h = hash_senha("x")
    assert h.startswith("pbkdf2$200000$")
    assert h != hash_senha("x")  # salt diferente a cada chamada
