#!/usr/bin/env python3
"""Run ONCE on your own computer to authorise uploads to your channel.

  pip install google-auth-oauthlib
  python get_youtube_token.py path/to/client_secret.json

A browser opens; sign in with the Google account that owns DS Cognition Hub and pick that channel.
Copy the three printed values into GitHub -> Settings -> Secrets and variables -> Actions.

Renewing the login later: run the same command and replace only YT_REFRESH_TOKEN. If the GitHub CLI (gh) is
installed and signed in, add --save and the script stores the new token in the repository secret itself, without
showing it:  python get_youtube_token.py client_secret.json --save
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]   # watch time and retention for the daily analysis

args = [a for a in sys.argv[1:] if not a.startswith("--")]
path = args[0] if args else "client_secret.json"
flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
info = json.load(open(path))["installed"]
granted = set(getattr(creds, "granted_scopes", None) or creds.scopes or [])
print("\nPermissions granted:")
for sc in SCOPES:
    print("  [x]" if sc in granted else "  [ ] MISSING", sc.rsplit("/", 1)[-1])
if not all(sc in granted for sc in SCOPES):
    print("\nNot all boxes were ticked on Google's permission page. Run this again and tick every box.")
    sys.exit(1)
# Make sure this login is for the right channel before anything is printed.
CHANNEL_ID = "UCN1ljyGTYUKyV6dLJNY3xyA"   # DS Cognition Hub
from google.auth.transport.requests import AuthorizedSession
items = AuthorizedSession(creds).get("https://www.googleapis.com/youtube/v3/channels",
                                     params={"part": "snippet", "mine": "true"}).json().get("items", [])
names = [(i["snippet"]["title"], i["id"]) for i in items]
print("\nThis login controls the channel:", ", ".join(n for n, _ in names) or "(no channel)")
if CHANNEL_ID not in [i for _, i in names]:
    print("\nWRONG ACCOUNT: this is not DS Cognition Hub. Nothing to copy. Run the command again and choose the\n"
          "other Google account (or, on the channel list, the DS Cognition Hub channel).")
    sys.exit(1)
print("Correct channel.")

if "--save" in sys.argv:
    import subprocess
    repo = "darshilshah3008/dscognition-autotube"
    for key, val in (("YT_CLIENT_ID", info["client_id"]), ("YT_CLIENT_SECRET", info["client_secret"]),
                     ("YT_REFRESH_TOKEN", creds.refresh_token)):
        subprocess.run(["gh", "secret", "set", key, "-R", repo], input=val, text=True, check=True)
    print("\nAll three secrets saved in", repo, "- nothing else to do.")
    sys.exit(0)
print("\nAdd these as GitHub Actions secrets:\n")
print("YT_CLIENT_ID     =", info["client_id"])
print("YT_CLIENT_SECRET =", info["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
try:  # Windows: put the refresh token on the clipboard, so a long wrapped line cannot be copied wrongly
    import subprocess
    subprocess.run("clip", input=creds.refresh_token, text=True, check=True, shell=True)
    print("\nThe YT_REFRESH_TOKEN value is now on your clipboard: in GitHub open the YT_REFRESH_TOKEN secret,\n"
          "click in the box, press Ctrl+V, then Update secret. Do not copy it from this window.")
except Exception:
    pass
