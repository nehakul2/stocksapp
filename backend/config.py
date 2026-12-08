"""Centralized application environment configuration."""

import os


def app_environment() -> str:
    env = os.environ.get("APP_ENV", "").strip().lower()

    if env and env not in {"development", "testing", "staging", "production"}:
        raise RuntimeError("Invalid APP_ENV configuration.")

    if env:
        return env

    if os.environ.get("RAILWAY_ENVIRONMENT"):
        return "production"

    return "development"


def is_managed_environment() -> bool:
    return (
        app_environment() in {"staging", "production"}
        or bool(os.environ.get("RAILWAY_ENVIRONMENT"))
    )