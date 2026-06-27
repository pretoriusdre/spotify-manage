# spotify-manage

Tools to manage Spotify playlists via the Spotify API.

## Scripts

### `run_stew.py` — daily automation
Runs the full daily pipeline without interaction. Intended for cron.
1. **Cook perpetual stew** — picks weighted-random tracks from the local database and refreshes the perperual stew playlist
2. **Copy stew leftovers** — copies the last 7 days of stew tracks to a separate leftovers playlist
3. **Randomise liked songs** — shuffles all liked songs into a target playlist

### `copy_stew_leftovers.py`
Standalone script to copy the last 7 days of stew history to the leftovers playlist. Tracks are ordered chronologically by first appearance.

### `randomise_tracks.py` — interactive menu
Run directly for manual operations:
- `L` — randomise liked songs into the target playlist
- `S` — make someone another playlist (draws from a staging playlist, excludes previous selections)
- `D` — manually trigger perpetual stew

## Environment variables

Copy `.env sample` to `.env` and fill in the values.

| Variable | Description |
|---|---|
| `SPOTIFY_CLIENT_ID` | API client ID from the [Spotify developer dashboard](https://developer.spotify.com/dashboard) |
| `SPOTIFY_CLIENT_SECRET` | API client secret |
| `SPOTIFY_REDIRECT_URI` | OAuth redirect URI (must match what's set in the dashboard) |
| `SPOTIFY_USERNAME` | Your Spotify username |
| `SPOTIFY_RANDOM_PLAYLIST_ID` | Target playlist for randomised liked songs |
| `SPOTIFY_INFINITE_STEW_PLAYLIST_ID` | Target playlist for the perpetual stew |
| `SPOTIFY_LEFTOVER_INFINITE_STEW_PLAYLIST_ID` | Target playlist for last week's stew tracks |
| `SPOTIFY_DATABASE_PATH` | Path to the SQLite database (defaults to `spotify-database.db` in cwd) |
| `SPOTIFY_DB_N_TRACKS` | Number of tracks to add per stew run (prompts if unset) |
| `SPOTIFY_DB_RETAIN_TRACKS` | Tracks to keep from the previous stew run (default: 1) |
| `NTFY_TOPIC` | [ntfy.sh](https://ntfy.sh) topic for push notifications (failures + reauth warnings) |
| `SPOTIFY_REAUTH_WARN_DAYS` | Warn once the refresh token is this many days old (default: 150) |

The `.env` file, `.cache` (OAuth token), `.cache_meta.json`, and `spotify-database.db` are gitignored and must never be committed.

## Setup

```bash
uv sync
# copy and fill in .env
python authorize.py
```

`authorize.py` opens a browser for Spotify OAuth, caches the token in `.cache`, and records the authorization time in `.cache_meta.json`. After that you can run `python randomise_tracks.py` for the interactive menu.

## Authentication & token refresh

The access token (1 hour) is **refreshed automatically** by spotipy on every run using the refresh token stored in `.cache` — no action needed day to day. See Spotify's [refreshing tokens](https://developer.spotify.com/documentation/web-api/tutorials/refreshing-tokens) tutorial.

The **refresh token** itself lasts ~6 months and is *not* extended by refreshing, so it must be renewed periodically:

- **Proactive warning:** once the token is older than `SPOTIFY_REAUTH_WARN_DAYS` (default 150), each run sends a "reauthorize soon" ntfy push.
- **Fail-loud, never hang:** on a headless box, if `.cache` is missing or the refresh token is rejected, `run_stew.py` exits non-zero (via `ReauthRequired`) so `run_stew.sh` fires an ntfy failure alert — it will not silently block on an interactive prompt.

**To reauthorize** (when warned, or after `invalid_grant`): run `python authorize.py` **locally**, then copy the refreshed credentials to the Pi:

```bash
scp .cache .cache_meta.json root@raspberrypi:/root/spotify-manage/
```

**To verify auth** without a browser (works even without Premium — calls `GET /me`):

```bash
python authorize.py --check
```

## Raspberry Pi deployment

The repo includes `run_stew.sh`, a cron wrapper that runs the daily pipeline and sends a push notification on failure via [ntfy.sh](https://ntfy.sh).

**One-time setup on the Pi:**

```bash
# Install UV
curl -LsSf https://astral.sh/uv/install.sh | sh

# Install Python 3.14
uv python install 3.14

# Clone and install
git clone https://github.com/pretoriusdre/spotify-manage.git ~/spotify-manage
cd ~/spotify-manage
uv sync
```

Copy the following files from your local machine (these are not in the repo):
```
.env
.cache
.cache_meta.json
spotify-database.db
```

Update `SPOTIFY_DATABASE_PATH` in the Pi's `.env` to an absolute path, e.g. `/root/spotify-manage/spotify-database.db`.

**Cron job** (runs daily at 20:00 local time — adjust UTC offset as needed):
```
0 12 * * * /bin/bash /root/spotify-manage/run_stew.sh
```

**Updating the Pi:**
```bash
ssh root@raspberrypi "cd ~/spotify-manage && git pull"
```

**Failure notifications:** Install the [ntfy app](https://ntfy.sh) on your phone and subscribe to your `NTFY_TOPIC`. The Pi posts to `https://ntfy.sh/<topic>` on any non-zero exit, and Python posts a "reauthorize soon" warning as the refresh token nears its ~6-month limit.

If the refresh token expires (or you get a reauth warning), run `python authorize.py` locally and re-copy `.cache` + `.cache_meta.json` to the Pi (see [Authentication & token refresh](#authentication--token-refresh)).
