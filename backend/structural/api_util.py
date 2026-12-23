"""Shared error handling for the API routes of the practical tools."""
from __future__ import annotations

from contextlib import contextmanager

from fastapi import HTTPException

from .solver import ModelError


@contextmanager
def api_errors(what: str):
    """Turn calculation errors into HTTP errors the dialogs can show: ``with api_errors("Purlin design"): ...``"""
    try:
        yield
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(400, f"{what} could not be run: missing input {exc}") from exc
    except (ValueError, IndexError, TypeError, ZeroDivisionError) as exc:
        raise HTTPException(400, f"{what} could not be run: {exc}") from exc
