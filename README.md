# DS Cognition Hub: automated daily videos

> **Full plain-language description of the whole system: [docs/SYSTEM.md](docs/SYSTEM.md).** Daily analysis reports are in [state/reports/](state/reports/).

Every day at **08:47 IST** this repository runs on GitHub Actions (free) and publishes one video to
[@dscognitionhub7968](https://www.youtube.com/@dscognitionhub7968), in **Hindi**. (English can be switched back on in `config.yaml`.)
There are no manual steps after setup.

## What each run does

| Step | How |
|---|---|
| 1. Find news | Reads RSS from PIB (Govt of India), NASA, ESA, U.S. DoD, SpaceNews, Breaking Defense, Defense News, The Hindu and Space.com. Keeps defence/space items from the last 48 h that haven't been covered yet. |
| 2. Pick the topic | Claude picks the strongest story for your audience. On a slow news day it uses the next topic from the `evergreen_topics` list in `config.yaml`. |
| 3. Research with citations | Claude reads the full articles and runs up to 8 web searches to confirm each fact with a second source. **Only facts with a verbatim quote from a source are kept.** |
| 4. Source gate | The run stops if there are fewer than 15 cited facts, or if there's no official source and fewer than 3 independent sites. |
| 5. Script | A ~750-word script (5–6 min) that opens with the most striking fact. Each segment lists the evidence IDs it relies on. |
| 6. Fact-check | A **different model** checks every sentence against the quotes. Sentences that are unsupported or contradicted get deleted, and any number not found in the sources gets deleted too. If more than 15% fails, or fewer than 650 words survive, the script is rewritten once. If it fails again, **nothing is published that day**. |
| 7. Hindi version | Translated from the checked English script, adding no new facts. If any number differs from the English, the Hindi video is skipped. |
| 8. Voice | Microsoft neural voices (free): `en-IN-PrabhatNeural` and `hi-IN-MadhurNeural`. |
| 9. Visuals | Real photos from Wikimedia Commons and NASA, limited to licences that allow reuse (CC0, CC BY, CC BY-SA, public domain). Each one is credited on screen and in the description. A model picks the photos that really show the subject and rejects joke or merchandise images. The picture changes about every 9 seconds with a slow zoom. Each segment shows its source sites, burned-in captions and, where one stands out, a large on-screen number that is spoken and fact-checked. |
| 10. Upload | YouTube Data API: video, thumbnail, captions file, chapters, a full **Sources** list, image credits, and the AI-voice disclosure (`containsSyntheticMedia`). |

The video, script, evidence and fact-check report (with every deleted sentence and the reason) are kept as a
run artifact for 7 days under **Actions → the run → Artifacts**.

---

## One-time setup (about 30 minutes)

### 1. Put this folder in a GitHub repository
Create a repository (private is fine) and push this folder to it.

### 2. Anthropic API key
1. Go to https://console.anthropic.com, add billing and create an API key.
2. In **Console → Settings → Privacy/Tools**, make sure **web search is enabled** for your organisation.

### 3. YouTube API access
1. Go to https://console.cloud.google.com and create a project, e.g. `dscognition-autotube`.
2. **APIs & Services → Library**: enable **YouTube Data API v3**.
3. **OAuth consent screen**: choose External, add your own email as a test user, then click **Publish app**
   to move it to *In production*. While the app is in *Testing*, the token stops working after 7 days.
   You can stay unverified for your own use; you'll just see a warning screen once.
4. **Credentials → Create credentials → OAuth client ID → Desktop app**, then download the JSON as `client_secret.json`.
5. On your own computer:
   ```bash
   pip install google-auth-oauthlib
   python get_youtube_token.py client_secret.json
   ```
   Sign in with the account that owns **DS Cognition Hub** and choose that channel.

### 4. ⚠️ Request the YouTube API audit (required for *public* uploads)
Google forces every video uploaded through a new, unaudited API project to **private**, whatever the code
asks for. To publish publicly with no human step, submit the free
**YouTube API Services – Audit and Quota Extension Form** (search that name, or look under
*YouTube Data API v3 → Quotas* in Cloud Console). Describe the project as "a single-channel tool that
uploads my own channel's videos". Approval usually takes a few weeks.

*Until it's approved*, videos upload as private. Open YouTube Studio and switch them to Public;
that takes a few seconds per video.

### 5. Add GitHub secrets
In the repository go to **Settings → Secrets and variables → Actions → New repository secret** and add:

| Name | Value |
|---|---|
| `ANTHROPIC_API_KEY` | from step 2 |
| `YT_CLIENT_ID` | printed by `get_youtube_token.py` |
| `YT_CLIENT_SECRET` | printed by `get_youtube_token.py` |
| `YT_REFRESH_TOKEN` | printed by `get_youtube_token.py` |

### 6. Check your channel
* **Verify your phone number** at https://www.youtube.com/verify. Without it, custom thumbnails and videos
  over 15 minutes are blocked.
* Optional: create an "English" and a "Hindi" playlist and put their IDs in `config.yaml` → `youtube.playlist_ids`.

### 7. Test, then let it run
**Actions → Daily video → Run workflow** with *dry_run* ticked. Download the artifact and watch the video.
Once you're happy with it, the daily schedule takes over.

---

## Everyday controls

* **Make a video on a specific topic now:** Actions → Daily video → Run workflow → type the topic.
* **Change the time:** edit `cron` in `.github/workflows/daily-video.yml` (it's in UTC; IST = UTC + 5:30).
* **Add English back:** restore the commented-out `en` entry under `languages` in `config.yaml`.
* **Different voice:** change `voice` (e.g. `en-IN-NeerjaNeural`, `hi-IN-SwaraNeural`).
* **Background music:** add a royalty-free track as `assets/music.mp3`. Only use music you have the rights to.
* **Add news sources:** add RSS feeds under `feeds`. Mark government and agency feeds `tier: official`.
* **Stricter or looser fact-checking:** `video.max_unsupported_ratio` and `video.min_words`.
* **A failed run** means a source or fact-check gate stopped it, or an API error. GitHub emails you, and `report.json` in the artifact says why.

## Running it on your own computer
```bash
pip install -r requirements.txt     # also needs ffmpeg installed
export ANTHROPIC_API_KEY=...
python run.py --dry-run             # full run without uploading
python run.py --offline tests/sample_script.json --dry-run --fake-tts   # render test, no API calls
```

## Costs
* GitHub Actions: free on public repos. Private repos get 2,000 free minutes a month, and a run takes roughly 15–25 minutes.
* Voices, images and YouTube API: free.
* Claude API: research, web searches, writing, an independent check and translation for two videos a day.
  Expect roughly a few dollars a day. Check **Console → Usage** after the first week.

## Things to know
* YouTube's monetisation rules penalise "mass-produced, repetitive" content. Daily explainers with real
  sources, varied topics and a clear point of view are the safest approach. Reply to comments yourself when you can.
* No automated check is perfect. Every sentence must trace back to a source quote, but the source itself can be wrong.
  The description invites viewers to report errors, and you can pin corrections.
* Fonts: Poppins (SIL Open Font License), bundled in `assets/fonts`. It covers both Latin and Devanagari.

## Presenter intro (AI avatar)

Drop avatar clips into `assets/presenter/` as `.mp4`, one per outfit. Each daily video opens with one of
them, picked by date so the outfit changes from day to day. The clip is scaled to 1080p, gets the channel
bar, and its length is added to the chapter and caption timings. The description notes that the presenter
is an AI avatar. Set `video.presenter_intro: false` in `config.yaml` to turn it off.

## Video format: "3 सवाल"

Every video uses the same structure, chosen from YouTube's own retention guidance and common explainer practice:

1. **Cold open** (first ~25 s): the most striking fact first, why it matters to India, the three questions, one open loop.
2. **Presenter welcome** (clip from `assets/presenter/`), placed after the hook so the first 30 seconds deliver what the title promised.
3. **सवाल 1/3** what happened and how it works, **सवाल 2/3** where India stands, **सवाल 3/3** what India should do next.
   Each part is setup -> tension -> payoff, and each new part starts with a one-line re-hook.
4. **Recap**: the title's question answered in one sentence, three takeaways, what to watch next, call to action.

Segments carry a `part` number (0-3); the renderer shows a "सवाल n/3" chip with progress dots, and headings are
written as questions so the chapter list reads as a map of the video.

## Shorts, topic choice and schedule

- **Shorts:** each run also renders `short.mp4`, a vertical 1080x1920 cut of the cold open with the thumbnail hook and
  large captions, and uploads it after the main video with a link to it. Turn off with `video.shorts: false`.
- **Topic choice:** the picker prefers Indian stories, then foreign stories that involve India, then the biggest world
  story with a strong India comparison.
- **Schedule:** both channels are released at exactly 18:30 IST. The runs start about 16:40 IST, upload the video as private with YouTube's scheduled publish at 18:30, and post Facebook and Instagram once it is public (`youtube.publish_at_ist` in each channel's settings).

## Weekly programme and series (from 4 Dec 2026)

The channels no longer publish a news video every day. Each settings file has a `programme.week` (which kind of
video on which weekday, IST) and `formats` (the series: their topic lists, questions and playlists):

| Channel | Days |
|---|---|
| DS Cognition Hub | Mon news, Wed **Bharat ke Builders** (one private company), Fri news, Sun **Mauka** (careers and startup routes) |
| Edge Cognition | Tue news, Thu **Run It Yourself** (local AI on your own hardware), Sat **Firmware to Edge AI** |

On other days the run only measures the channel and writes the daily report. Every script also passes a
**value check** after the fact-check (what does the viewer get?), and the daily kit carries drafts for LinkedIn,
Telegram, a carousel and a community post. Details and controls: `docs/SYSTEM.md`, last section.

## Defence and space on alternate days

Each run looks at the last published video in `state/history.json` and makes the opposite kind: after a space video
comes a defence video, and so on. The picker only considers stories of the day's category (falling back to an
evergreen topic of that category), and the video is filed in the matching playlist from `youtube.playlists`.
A topic forced with `--topic` is not affected.

## Facebook Page

When the repository has the secrets `FB_PAGE_ID` and `FB_PAGE_TOKEN`, every run also shares the new video on the
Page: a link post (English text written with the script, plus the YouTube link and hashtags), the Short as a
Reel, and a comment on the Reel with the clickable link. Without the secrets nothing is posted.

One-time setup (in the Page owner's Facebook account):

1. developers.facebook.com -> My Apps -> Create App (type "Business"), then add the product "Facebook Login for Business".
2. Tools -> Graph API Explorer: choose the app, "Get Page Access Token", pick the Page, and add the permissions
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `pages_manage_engagement`.
3. Tools -> Access Token Debugger: paste the token, "Extend Access Token", then use the extended user token in
   Graph API Explorer to call `me/accounts`; the `access_token` shown for the Page is a long-lived Page token.
4. App settings -> Basic: add a privacy policy URL, then switch the app from Development to **Live**. Posts made
   by an app in Development mode are only visible to people with a role on the app.
5. GitHub -> Settings -> Secrets and variables -> Actions: add `FB_PAGE_ID` (100064256642115) and `FB_PAGE_TOKEN`.

## Instagram

When Instagram is set up, every run also posts the day's Short as a Reel on https://www.instagram.com/dscognitionhub/
(`autotube/instagram.py`): a 3-second "पूरा वीडियो देखें / YouTube पर / @dscognitionhub7968 / Link in bio" end card
is added to the Short, the caption is the hook plus a YouTube line and hashtags, the Reel is also shown in the
profile grid, and a first comment gives the full video's link. The file is uploaded directly (Meta's resumable
upload), so no public video URL is needed. Settings are under `instagram:` in `config.yaml`; a channel without
that section (Edge Cognition) never posts to Instagram. Any Instagram error is logged and the run carries on.

One-time setup:

1. Instagram app -> Settings -> Account type and tools -> switch @dscognitionhub to a **Professional** account
   (Creator or Business).
2. Link it to the Facebook Page DS_Cognition_Hub (Page ID 428576724630693): Facebook Page -> Settings -> Linked
   accounts -> Instagram -> Connect (or Accounts Center). This also makes Instagram's own "Share to Facebook"
   go to the Page instead of the personal profile.
3. In the Meta app "DS Cognition Hub Publisher": Add use case -> **Manage messaging & content on Instagram** ->
   "API setup with Facebook login" -> add the content permissions and `instagram_manage_comments`.
4. Token (done 20 Nov 2026): Meta Business Settings (portfolio DARSHIL SHAH) -> Apps: the app is added;
   System users -> `autotube-publisher` has the Page, @dscognitionhub and the app assigned; Generate token ->
   this app, expiry **Never**, permissions `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`,
   `pages_manage_engagement`, `business_management`, `instagram_basic`, `instagram_content_publish`,
   `instagram_manage_comments`. (The Graph API Explorer route did not work for this Business-type app.)
5. GitHub secrets: that token goes in `FB_PAGE_TOKEN`, with `FB_PAGE_ID` = 428576724630693. It serves both
   Facebook (the code exchanges it for the Page token at run time) and Instagram; the Instagram account ID is
   looked up from the Page. Optional overrides: `IG_ACCESS_TOKEN`, `IG_USER_ID`.
6. GitHub -> Actions -> **Instagram check** -> Run workflow. It prints the account it will post to and the
   publishing quota; nothing is posted.

Local preview of the end card: `python -m autotube.instagram --end-card out/.../hi/short.mp4`.
Instagram cannot pin comments through the API; pin the first comment in the app if wanted.

## A second channel: Edge Cognition

`python run.py --channel edge` runs the same pipeline for https://www.youtube.com/@EdgeCognition (English, AI inside
machines, "3 Levels" format). Its settings and prompts are in `channels/edge.yaml`, its records in `state/edge/`,
its workflow is "Daily video (Edge Cognition)". See the last sections of `docs/SYSTEM.md`.

    python run.py --channel edge --offline tests/sample_edge.json --dry-run --fake-tts   # render test
    python run.py --channel edge --check-feeds                                           # what the news feeds return

### Edge Cognition on Facebook

Every Edge video is also shared on the Edge Cognition Page (https://www.facebook.com/profile.php?id=1370056349532221):
a link post, the vertical cold-open video as a Reel with an English "Watch the full video on YouTube" end card, and a
comment on the Reel with the clickable link. The end card texts are under `facebook:` in `channels/edge.yaml`
(and in `config.yaml` for DS Cognition Hub, in Hindi).

**All three Shorts go to Facebook.** On both channels the first Short is posted as a Reel straight away and the
two question Shorts as Reels scheduled for the same times as on YouTube. Facebook does not allow comments before a
scheduled Reel is live, so the next daily run adds the full-video link comment to every scheduled Reel whose time
has passed (recorded as `facebook_scheduled` in the history; a link already commented is never posted twice).
Set `facebook: {question_reels: false}` to post only the first one.

**Edge Cognition YouTube Shorts** are on: the video plus three Shorts a day, like DS Cognition Hub. Since June 2026
YouTube counts uploads separately (100 a day per Google project, 1 unit each), so one shared project covers both
channels.

The Page is in the DARSHIL SHAH business portfolio and assigned to the system user autotube-publisher, so the same
never-expiring `FB_PAGE_TOKEN` posts to both Pages; the Edge workflow uses Page ID 1370056349532221 unless
`FB_PAGE_ID_EDGE` / `FB_PAGE_TOKEN_EDGE` are set. To confirm both Pages: Actions -> "Facebook check" -> Run workflow.

### Edge Cognition on Instagram

`instagram:` in `channels/edge.yaml` posts each video's first Short as a Reel with an English end card ("Link in
bio") and a comment with the full-video link. The account is found through the Edge Facebook Page, so it needs:
an Instagram Professional (Creator) account, linked to the Edge Cognition Page, added to the DARSHIL SHAH business
portfolio and assigned to the system user autotube-publisher (Content, Community activity, Insights). No new
secret or token. To confirm: Actions -> "Instagram check" (it checks both channels).

