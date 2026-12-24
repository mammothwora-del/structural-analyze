"""Shared error handling for the API routes of the practical tools."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from html import unescape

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


def with_thai_notes(result: dict, notes: Callable[[dict], list[str]]) -> dict:
    """The result of a design with ``notes_th``: the notes of the Thai calculation sheet (written for HTML) as plain text."""
    return {**result, "notes_th": [unescape(n) for n in notes(result)]}
