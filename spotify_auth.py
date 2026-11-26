"""Centralised Spotify authentication and token-refresh handling.

spotipy already auto-refreshes the 1-hour access token using the refresh token
stored in `.cache` on every run. This module hardens the *edges* for unattended
headless operation:

  - Fail fast (raise ReauthRequired) instead of hanging on an interactive prompt
    when the cache is missing or the refresh token is rejected.
  - Proactively warn (via ntfy) before the ~6-month refresh-token lifetime runs
    out, since refreshing does not extend it.

See: https://developer.spotify.com/documentation/web-api/tutorials/refreshing-tokens
"""

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import spotipy
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

# Scopes required across all operations (liked songs + playlist editing).
SPOTIFY_SCOPE = (
    'user-library-read playlist-modify-public '
    'playlist-modify-private user-library-modify'
)

# Anchor paths to this file's directory so they are independent of cwd.
_BASE_DIR = Path(__file__).resolve().parent
CACHE_PATH = _BASE_DIR / '.cache'
META_PATH = _BASE_DIR / '.cache_meta.json'

# Spotify refresh tokens last ~6 months and refreshing does not extend them.
# Warn well before that so there is time to reauthorize.
DEFAULT_WARN_DAYS = 150


# spotipy defaults (5s timeout, 3 retries, 0.3 backoff) were too tight for
# Spotify's occasional flakiness: a single slow page or a short burst of 503s
# killed the whole unattended run (2026-11-25/26). Backoff 1.0 waits roughly
# 0, 2, 4, 8, 16, 32s between attempts (~1 min total).
_CLIENT_KWARGS = dict(
    requests_timeout=20,
    retries=6,
    status_retries=6,
    backoff_factor=1.0,
)


class ReauthRequired(Exception):
    """Raised when interactive reauthorization is needed and cannot be done here.

    Letting this propagate out of run_stew.py yields a non-zero exit, which
    run_stew.sh turns into a high-priority ntfy failure alert.
    """


def get_auth_manager(open_browser: bool) -> SpotifyOAuth:
    """Build a SpotifyOAuth with an explicit, cwd-independent cache path."""
    return SpotifyOAuth(
        client_id=os.environ.get('SPOTIFY_CLIENT_ID'),
        client_secret=os.environ.get('SPOTIFY_CLIENT_SECRET'),
        redirect_uri=os.environ.get('SPOTIFY_REDIRECT_URI'),
        scope=SPOTIFY_SCOPE,
        cache_path=str(CACHE_PATH),
        open_browser=open_browser,
    )


def get_spotify_client(interactive: bool = False) -> spotipy.Spotify:
    """Return an authenticated Spotify client.

    interactive=True  -> manual use; allow the browser OAuth flow on first run.
    interactive=False -> unattended use; never prompt. If the cache is missing or
                         the refresh token is rejected, raise ReauthRequired
                         instead of hanging on an interactive prompt.
    """
    auth_manager = get_auth_manager(open_browser=interactive)

    if interactive:
        # Let spotipy run the browser flow / refresh as needed.
        return spotipy.Spotify(auth_manager=auth_manager, **_CLIENT_KWARGS)

    token_info = auth_manager.cache_handler.get_cached_token()
    if not token_info:
        raise ReauthRequired(
            f'No cached token at {CACHE_PATH}. Run `python authorize.py` '
            'locally and copy .cache (+ .cache_meta.json) to this machine.'
        )

    try:
        # Refreshes the access token if expired; returns None on failure.
        token_info = auth_manager.validate_token(token_info)
    except SpotifyOauthError as exc:
        raise ReauthRequired(
            'Refresh token rejected (likely expired/revoked). Run '
            '`python authorize.py` locally and recopy .cache to this machine.'
        ) from exc

    if not token_info:
        raise ReauthRequired(
            'Cached token could not be validated. Run `python authorize.py` '
            'locally and recopy .cache to this machine.'
        )

    return spotipy.Spotify(auth_manager=auth_manager, **_CLIENT_KWARGS)


def record_authorization(now: datetime | None = None) -> None:
    """Record when a full (interactive) authorization happened.

    This anchors the proactive expiry warning. Called by authorize.py after a
    successful browser flow, since that is when a fresh refresh token is issued.
    """
    now = now or datetime.now(timezone.utc)
    META_PATH.write_text(json.dumps({'authorized_at': now.isoformat()}))


def get_token_age_days() -> float | None:
    """Days since the last full authorization, or None if unknown."""
    if not META_PATH.exists():
        return None
    try:
        authorized_at = datetime.fromisoformat(
            json.loads(META_PATH.read_text())['authorized_at']
        )
    except (ValueError, KeyError, json.JSONDecodeError):
        return None
    return (datetime.now(timezone.utc) - authorized_at).total_seconds() / 86400


def notify(message: str, title: str = 'spotify-manage',
           priority: str = 'default', tags: str = '') -> None:
    """Best-effort push notification via ntfy.sh. No-op if NTFY_TOPIC unset."""
    topic = os.environ.get('NTFY_TOPIC')
    if not topic:
        return
    headers = {'Title': title, 'Priority': priority}
    if tags:
        headers['Tags'] = tags
    req = urllib.request.Request(
        f'https://ntfy.sh/{urllib.parse.quote(topic)}',
        data=message.encode('utf-8'),
        headers=headers,
        method='POST',
    )
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as exc:  # notifications must never break the run
        print(f'Warning: failed to send ntfy notification: {exc}')


def warn_if_token_expiring() -> None:
    """Send an ntfy nudge if the refresh token is approaching its ~6-month limit."""
    warn_days = int(os.environ.get('SPOTIFY_REAUTH_WARN_DAYS') or DEFAULT_WARN_DAYS)
    age = get_token_age_days()
    if age is None or age < warn_days:
        return
    print(f'Refresh token is {age:.0f} days old (warn threshold {warn_days}).')
    notify(
        f'Spotify refresh token is {age:.0f} days old and will expire around '
        '6 months. Run `python authorize.py` locally and recopy .cache soon.',
        title='spotify-manage: reauthorize soon',
        priority='high',
        tags='warning',
    )
