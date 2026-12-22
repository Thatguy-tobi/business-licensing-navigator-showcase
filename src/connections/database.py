"""Shared Neo4j AuraDB connection, configured from .env.

The driver checks AuraDB's certificate against certifi's list of trusted root authorities.
Windows' own store on this machine lacks the root that AuraDB's certificate chains to, so the
default `neo4j+s://` setting fails with "self-signed certificate in certificate chain".
The connection stays encrypted and verified; only the list of trusted roots changes.
"""

import os
import threading

import certifi
from dotenv import load_dotenv
from neo4j import Driver, GraphDatabase, TrustCustomCAs

from .. import config

_shared: tuple[Driver, str] | None = None
_shared_lock = threading.Lock()


def connect() -> tuple[Driver, str]:
    """Return a connected driver and the database name."""
    load_dotenv(config.ENV_FILE)
    uri = os.environ["NEO4J_URI"].replace("neo4j+s://", "neo4j://")
    driver = GraphDatabase.driver(
        uri,
        auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"]),
        encrypted=True,
        trusted_certificates=TrustCustomCAs(certifi.where()),
    )
    driver.verify_connectivity()
    return driver, os.environ.get("NEO4J_DATABASE", "neo4j")


def shared() -> tuple[Driver, str]:
    """One driver for the whole process, created on first use. The lock stops several threads (the
    RAG evaluation runs four agents at once) from each opening a driver of their own."""
    global _shared
    if _shared is None:
        with _shared_lock:
            if _shared is None:
                _shared = connect()
    return _shared
