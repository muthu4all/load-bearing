import pytest

oqs = pytest.importorskip("oqs")

from app import crypto_box


def test_round_trip():
    kem, public_key = crypto_box.new_keypair()
    ciphertext, secret = crypto_box.seal_key(public_key)
    assert crypto_box.open_key(kem, ciphertext) == secret
