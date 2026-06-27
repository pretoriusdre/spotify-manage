from dotenv import load_dotenv
load_dotenv()

from spotify_auth import get_spotify_client, warn_if_token_expiring
from randomise_tracks import SpotifyManager

# Fail fast (ReauthRequired -> non-zero exit -> ntfy alert) instead of hanging
# on an interactive prompt if the cache is missing or the refresh token is dead.
sp = get_spotify_client(interactive=False)
warn_if_token_expiring()

manager = SpotifyManager(sp=sp)
manager.cook_perpetual_stew()
manager.copy_stew_to_leftovers()
manager.randomise_liked_tracks(require_confirmation=False)
