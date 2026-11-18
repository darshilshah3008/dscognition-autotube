#!/usr/bin/env python3
"""Run ONCE on your own computer to authorise uploads to your channel.

  pip install google-auth-oauthlib
  python get_youtube_token.py path/to/client_secret.json

A browser opens; sign in with the Google account that owns DS Cognition Hub and pick that channel.
Copy the three printed values into GitHub -> Settings -> Secrets and variables -> Actions.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]   # watch time and retention for the daily analysis

path = sys.argv[1] if len(sys.argv) > 1 else "client_secret.json"
flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
info = json.load(open(path))["installed"]
print("\nAdd these as GitHub Actions secrets:\n")
print("YT_CLIENT_ID     =", info["client_id"])
print("YT_CLIENT_SECRET =", info["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
