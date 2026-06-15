from unittest.mock import patch
from trbc_menubar import keychain


def test_set_then_get_round_trips():
    with patch("keyring.set_password") as setp, patch("keyring.get_password") as getp:
        keychain.set_key("sk-ant-123")
        setp.assert_called_once_with("trbc-translator", "anthropic_api_key", "sk-ant-123")
        getp.return_value = "sk-ant-123"
        assert keychain.get_key() == "sk-ant-123"


def test_has_key_true_when_present():
    with patch("keyring.get_password", return_value="sk-ant-123"):
        assert keychain.has_key() is True


def test_has_key_false_when_absent_or_blank():
    with patch("keyring.get_password", return_value=None):
        assert keychain.has_key() is False
    with patch("keyring.get_password", return_value=""):
        assert keychain.has_key() is False
