"""Generate a scrypt hash without echoing the password."""
from getpass import getpass

from auth_security import hash_password


def main():
    password = getpass("New admin password (minimum 24 characters): ")
    confirm = getpass("Confirm admin password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match.")
    try:
        print(hash_password(password))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
