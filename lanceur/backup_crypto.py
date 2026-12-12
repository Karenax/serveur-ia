"""Passphrase contract shared by the launcher and portable project archives."""
import base64
import hashlib

from cryptography.fernet import Fernet


def cipher(password, salt):
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        raise ValueError('Phrase de sauvegarde : 12 à 1024 caractères.')
    key = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000, 32)
    return Fernet(base64.urlsafe_b64encode(key))
