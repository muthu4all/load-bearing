"""The only place the order service touches cryptography.

Key exchange uses ML-KEM-768 (FIPS 203) through liboqs. Callers use
seal_key() and open_key(); nobody imports a crypto library directly.
"""
import oqs

KEM_ALGORITHM = "ML-KEM-768"


def new_keypair():
    kem = oqs.KeyEncapsulation(KEM_ALGORITHM)
    public_key = kem.generate_keypair()
    return kem, public_key


def seal_key(peer_public_key):
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as kem:
        ciphertext, shared_secret = kem.encap_secret(peer_public_key)
    return ciphertext, shared_secret


def open_key(kem, ciphertext):
    return kem.decap_secret(ciphertext)
