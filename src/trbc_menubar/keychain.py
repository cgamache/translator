import keyring

SERVICE = "trbc-translator"
ACCOUNT = "anthropic_api_key"


def get_key() -> str | None:
    return keyring.get_password(SERVICE, ACCOUNT)


def set_key(value: str) -> None:
    keyring.set_password(SERVICE, ACCOUNT, value)


def has_key() -> bool:
    return bool(get_key())
