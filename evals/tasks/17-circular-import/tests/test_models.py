import importlib

import pytest


def test_valid_user() -> None:
    models = importlib.import_module("app.models")
    assert models.User("a@b.com").email == "a@b.com"


def test_invalid_email_is_rejected() -> None:
    models = importlib.import_module("app.models")
    with pytest.raises(ValueError):
        models.User("not-an-email")


def test_describe() -> None:
    validators = importlib.import_module("app.validators")
    models = importlib.import_module("app.models")
    assert validators.describe(models.User("a@b.com")) == "User <a@b.com>"
