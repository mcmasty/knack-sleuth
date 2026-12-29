"""Core functionality for loading Knack application metadata.

This module provides the core metadata loading functionality that can be
used both by the CLI and as a library by other codebases.

The cache primitives (:func:`find_valid_cache`, :func:`fetch_metadata_from_api`,
and :func:`write_cache`) are the single source of truth for how metadata is
located, fetched, and persisted. Both the library entry point
(:func:`load_app_metadata`) and the CLI compose these primitives so the caching
behavior stays consistent across every code path.
"""

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from knack_sleuth.config import (
    KNACK_API_BASE_URL,
    KNACK_BUILDER_BASE_URL,
    KNACK_NG_BUILDER_BASE_URL,
    Settings,
)
from knack_sleuth.models import Application, KnackAppMetadata


def builder_url(
    application: Application,
    scene_key: str,
    view_key: str | None = None,
    view_type: str | None = None,
    next_gen: bool = False,
) -> str:
    """Build a deep link into the Knack builder.

    The grammar is ``{account_slug}/{app_slug}/pages/{scene_key}``, optionally
    followed by ``/views/{view_key}/{view_type}``. Both slugs are required and
    they are different values -- the account owns the app.

    A view-level link is the only way to reach an orphaned view: it is absent
    from the page layout, so the builder canvas never draws anything to click.
    """
    base = KNACK_NG_BUILDER_BASE_URL if next_gen else KNACK_BUILDER_BASE_URL
    account_slug = application.account.get("slug") or application.slug
    url = f"{base}/{account_slug}/{application.slug}/pages/{scene_key}"
    if view_key:
        url = f"{url}/views/{view_key}"
        if view_type:
            url = f"{url}/{view_type}"
    return url


def get_cache_dir() -> Path:
    """Return the directory where metadata cache files live, creating it if needed.

    Resolution order:
    1. ``KNACK_CACHE_DIR`` environment variable (or .env setting)
    2. ``$XDG_CACHE_HOME/knack-sleuth``
    3. ``~/.cache/knack-sleuth``
    """
    settings = Settings()
    if settings.knack_cache_dir:
        cache_dir = Path(settings.knack_cache_dir).expanduser()
    else:
        xdg = os.environ.get("XDG_CACHE_HOME", "")
        base = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
        cache_dir = base / "knack-sleuth"

    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def find_cache_files(app_id: str | None = None) -> list[Path]:
    """All cache files (optionally for one app), newest first."""
    # None alone means every app: an empty ID must not match another app's cache.
    owner = "*" if app_id is None else app_id
    pattern = f"{owner}_app_metadata_*.json"
    return sorted(get_cache_dir().glob(pattern), reverse=True)


def find_valid_cache(
    app_id: str, max_age: timedelta | None = None
) -> tuple[Path, float] | None:
    """Find the most recent non-stale cache file for an application.

    Looks in the cache directory (see :func:`get_cache_dir`) for cache files
    matching the app's naming pattern and returns the newest one that is
    younger than ``max_age``.

    Args:
        app_id: Knack application ID.
        max_age: Maximum age before a cache file is considered stale.
                 Defaults to the ``KNACK_CACHE_TTL_HOURS`` setting (24h).

    Returns:
        A ``(path, age_in_hours)`` tuple for the freshest valid cache file, or
        ``None`` if no usable cache file exists.
    """
    if max_age is None:
        max_age = timedelta(hours=Settings().knack_cache_ttl_hours)

    cache_files = find_cache_files(app_id)
    if not cache_files:
        return None

    latest = cache_files[0]
    age = datetime.now() - datetime.fromtimestamp(latest.stat().st_mtime)
    if age < max_age:
        return latest, age.total_seconds() / 3600
    return None


def fetch_metadata_from_api(app_id: str) -> dict:
    """Fetch raw application metadata from the public Knack metadata endpoint.

    The metadata endpoint is public: it only requires the application ID header
    and does not use an API key or any other authentication.

    Args:
        app_id: Knack application ID.

    Returns:
        The decoded JSON response as a dict.

    Raises:
        httpx.HTTPStatusError: If the API responds with an error status.
        httpx.RequestError: If the network request fails.
    """
    api_url = f"{KNACK_API_BASE_URL}/applications/{app_id}"
    response = httpx.get(
        api_url,
        headers={"X-Knack-Application-Id": app_id},
        timeout=30.0,
    )
    response.raise_for_status()
    return response.json()


def write_cache(app_id: str, data: dict) -> Path:
    """Write raw metadata to a timestamped file in the cache directory."""
    timestamp = datetime.now().strftime("%Y%m%d%H%M")
    cache_path = get_cache_dir() / f"{app_id}_app_metadata_{timestamp}.json"
    with cache_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return cache_path


def load_app_metadata(
    file_path: Path | None = None,
    app_id: str | None = None,
    refresh: bool = False,
    no_cache: bool = False,
) -> KnackAppMetadata:
    """
    Load Knack application metadata from file or API.

    This function can be used both by the CLI and as a library function.

    Args:
        file_path: Path to a local JSON metadata file. If provided, loads from file.
        app_id: Knack application ID. If provided without file_path, fetches from API.
                Note: The Knack metadata endpoint is public and does not require an API key.
        refresh: Force refresh from API, ignoring cache (only applies when using API).
        no_cache: Skip cache entirely - don't read from cache and don't write to cache.
                  Useful for library usage where you don't want filesystem side effects.

    Returns:
        KnackAppMetadata: Parsed Pydantic model of the application metadata.

    Raises:
        FileNotFoundError: If file_path is provided but doesn't exist.
        json.JSONDecodeError: If the JSON is invalid.
        httpx.HTTPStatusError: If API request fails.
        httpx.RequestError: If network connection fails.
        ValueError: If neither file_path nor app_id is provided.

    Examples:
        # Load from file
        metadata = load_app_metadata(file_path=Path("my_app.json"))

        # Load from API with caching
        metadata = load_app_metadata(app_id="abc123")

        # Load from API without any caching (library usage)
        metadata = load_app_metadata(app_id="abc123", no_cache=True)

        # Force refresh from API
        metadata = load_app_metadata(app_id="abc123", refresh=True)
    """
    settings = Settings()

    # Determine source: file or HTTP
    if file_path:
        # Load from file
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # JSON is UTF-8 whatever the locale says.
        with file_path.open(encoding="utf-8") as f:
            data = json.load(f)
        return KnackAppMetadata(**data)

    # Load from API (with optional caching)
    final_app_id = app_id or settings.knack_app_id

    if not final_app_id:
        raise ValueError(
            "App ID is required. Provide via app_id parameter or KNACK_APP_ID environment variable."
        )

    # Reuse a fresh cache file when allowed.
    if not no_cache and not refresh:
        cached = find_valid_cache(final_app_id)
        if cached:
            cache_path, _ = cached
            try:
                with cache_path.open(encoding="utf-8") as f:
                    data = json.load(f)
                return KnackAppMetadata(**data)
            except Exception:  # noqa: S110
                # Corrupt/unreadable cache: fall through to a fresh API fetch.
                pass

    # Fetch from the public Knack metadata endpoint (no API key required).
    data = fetch_metadata_from_api(final_app_id)
    app_export = KnackAppMetadata(**data)

    # Persist to cache unless caching is disabled.
    if not no_cache:
        write_cache(final_app_id, data)

    return app_export
