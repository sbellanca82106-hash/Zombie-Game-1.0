"""Wording for database errors, so the message matches the real cause."""

from __future__ import annotations

import psycopg

CONNECTION_ERRORS = (psycopg.OperationalError, psycopg.InterfaceError)
REJECTED_VALUE_ERRORS = (psycopg.errors.IntegrityError, psycopg.errors.DataError)


def describe_db_error(exc: BaseException) -> list[str]:
    """Message lines for a psycopg error.

    Only a real connection problem says "Could not reach PostgreSQL": a value
    the database refused (a failed CHECK, say) means the server was reached.
    """
    message = str(exc).strip()
    if isinstance(exc, CONNECTION_ERRORS):
        return [
            "Could not reach PostgreSQL:",
            f"  {message}",
            "Check that the server is running and the database settings are "
            "correct, then try again.",
        ]
    if isinstance(exc, REJECTED_VALUE_ERRORS):
        return [
            "The database rejected a value the simulation tried to save:",
            f"  {message}",
            "A setting in config/simulation_config.py is probably out of range "
            "(HUMAN_WEAPON_TIER_RANGE and ZOMBIE_STRENGTH_RANGE must start at 1 "
            "or more). Fix it and run again.",
        ]
    return [
        "A database error stopped the run:",
        f"  {message}",
    ]
