"""Simple route-plan cache so repeat requests skip OSRM entirely."""

from __future__ import annotations

import hashlib

from django.core.cache import cache

CACHE_TTL_SECONDS = 60 * 60  # 1 hour


def _cache_key(start: str, finish: str) -> str:
    raw = f"{start.strip().lower()}|{finish.strip().lower()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"route-plan:v2:{digest}"


def get_cached_plan(start: str, finish: str) -> dict | None:
    return cache.get(_cache_key(start, finish))


def set_cached_plan(start: str, finish: str, payload: dict) -> None:
    cache.set(_cache_key(start, finish), payload, CACHE_TTL_SECONDS)
