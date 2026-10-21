"""Authorize Spotify access (or check existing auth).

Run this LOCALLY (a browser opens on your machine), then copy the resulting
.cache and .cache_meta.json to the headless Pi:

    python authorize.py                     # do the OAuth flow, write .cache
    python authorize.py --check             # verify existing auth works

`--check` calls GET /me, which only needs a valid user token (NOT Premium), so
it validates the whole refresh infrastructure even without an active Premium
account.
"""

import argparse

from dotenv import load_dotenv

load_dotenv()

import spotipy  # noqa: E402  (must load env first)

from spotify_auth import (  # noqa: E402
    CACHE_PATH,
    META_PATH,
    ReauthRequired,
    get_spotify_client,
    get_token_age_days,
    record_authorization,
)


def _print_profile(sp) -> None:
    me = sp.current_user()
    name = me.get('display_name') or me.get('id')
    print(f'Authenticated as: {name} (id: {me.get("id")})')
    age = get_token_age_days()
    if age is not None:
        print(f'Refresh token age: {age:.0f} days')


def check() -> int:
    try:
        sp = get_spotify_client(interactive=False)
    except ReauthRequired as exc:
        print(f'Auth check FAILED: {exc}')
        return 1
    try:
        _print_profile(sp)
    except spotipy.SpotifyException as exc:
        if exc.http_status == 403 and 'premium' in str(exc.msg).lower():
            # The token refreshed and authenticated fine; only Premium is missing.
            age = get_token_age_days()
            age_note = f' (refresh token age: {age:.0f} days)' if age is not None else ''
            print(f'Auth OK - token refresh works{age_note}.')
            print('Premium not active for the app owner; playlist ops will fail '
                  'until Premium is restored. The auth infrastructure is ready.')
            return 0
        print(f'Auth check FAILED: {exc}')
        return 1
    print('Auth check OK.')
    return 0


def authorize() -> int:
    # Always run a fresh browser flow: reusing .cache would either crash on a
    # dead refresh token or keep the old one while record_authorization() resets
    # the expiry clock.
    CACHE_PATH.unlink(missing_ok=True)
    sp = get_spotify_client(interactive=True)
    _print_profile(sp)
    record_authorization()
    print(f'\nWrote {CACHE_PATH} and {META_PATH}.')
    print('Copy both to the Pi, e.g.:')
    print('    scp .cache .cache_meta.json root@raspberrypi:/root/spotify-manage/')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true',
                        help='Verify existing auth without launching a browser.')
    args = parser.parse_args()
    raise SystemExit(check() if args.check else authorize())
