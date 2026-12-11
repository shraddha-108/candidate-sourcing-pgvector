"""Prints two new secret keys for encrypting and hashing candidate phones/emails.

    python -m scripts.generate_contact_keys

Copy both lines into backend/.env ONCE, before the first candidate is saved, and keep
them safe: changing or losing them later makes stored contacts unreadable / unmatchable.
Nothing is written anywhere by this script.
"""

from app.core.contact_crypto import new_key

if __name__ == "__main__":
    print("Add these two lines to backend/.env (keep them secret, never commit them):\n")
    print(f"CONTACT_ENCRYPTION_KEY={new_key()}")
    print(f"CONTACT_HASH_KEY={new_key()}")
