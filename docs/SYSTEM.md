# DS Cognition Hub: how the automated channel works

This is the full description of the system: what runs each day, what it produces, what it learns from, what
still needs a person, and where everything is kept. It is written for the channel owner, not for a programmer.

Last updated: 18 November 2026.

## 1. What the system does

Once a day it makes and publishes one Hindi (Hinglish) explainer video about India's defence or space
programmes, plus a vertical Short cut from it. Defence and space alternate day by day. Every factual sentence is
taken from cited sources and checked before publishing. Before each new video it measures how the earlier ones
did, writes a report, and passes the lessons to the next script.

| Where | Address |
|---|---|
| YouTube channel | https://www.youtube.com/@dscognitionhub7968 |
| Facebook Page | https://www.facebook.com/profile.php?id=100064256642115 (Page ID 428576724630693) |
| X (Twitter) | https://x.com/DSCognitionHub |
| Telegram | https://t.me/DS_Cognition_Hub |
| Code and records | GitHub, private repository `darshilshah3008/dscognition-autotube` |

## 2. The daily run, step by step

The video is released at exactly 18:30 IST. The run starts at 16:41 IST (11:11 UTC; second start 17:07 IST), takes
25-45 minutes, and uploads the video and its first Short as private with YouTube's scheduled publish set to 18:30 IST
(`youtube.publish_at_ist`). It then waits until YouTube shows the video as public and only then posts the first
YouTube comment, Facebook and Instagram, so no link ever points at a private video. A run that reaches the upload
less than 3 minutes before 18:30, or after it, or more than `max_wait_minutes` (110) before it (a run started by
hand at another time of day) publishes at once. GitHub's scheduler can start late or skip a day; see section 9.

1. **Measure and learn** (`autotube/analysis.py`). Reads views, likes and comments for every published video and
   Short, writes the day's report, and produces up to six lessons. See section 3.
2. **Choose the day's category.** The opposite of the last published video: defence, then space, then defence.
3. **Find news** (`autotube/sources.py`). Reads the feeds listed in `config.yaml` (PIB, The Hindu, ThePrint
   Defence, Livefist, NASA, SpaceNews, Breaking Defense, Defense News, Space.com and others).
4. **Pick the topic** (`research.pick_topic`). Prefers, in order: an Indian story; a foreign story that involves
   India; the biggest world story with a strong India comparison. It sees how past videos performed and
   yesterday's lessons about topics. If no news item is strong enough it uses a standby topic from `config.yaml`.
5. **Research** (`research.research`). Searches the web and keeps only facts that come with a quoted source.
   The video is abandoned if there are fewer than 15 facts or the sources are too thin.
6. **Write the script** (`research.write_script`) in the fixed "3 सवाल" format, section 4, following the lessons.
7. **Fact-check** (`research.fact_check`). A second, stronger model checks every sentence against the evidence
   and removes anything unsupported, including any number that is not in the evidence.
8. **Rewrite in Hinglish** (`research.translate_hindi`). Everyday Hindi with technical words in English. A
   version that introduces a number not in the original is rejected.
9. **Voice** (`autotube/tts.py`). Microsoft's Hindi male voice, slightly faster than normal.
10. **Pictures** (`autotube/visuals.py`). Freely licensed photos from Wikimedia Commons and NASA, chosen by a
    model from the candidates, with the credit shown on screen and listed in the description.
11. **Render** (`autotube/render.py`). Each segment becomes moving photos with the heading, a "सवाल n/3"
    progress chip, large captions and source labels. The presenter's welcome clip goes in after the opening hook.
12. **Thumbnail.** One to three English words in capitals over the subject's photo, with the presenter's cut-out.
    The outfit colour and the layout rotate so consecutive thumbnails look different.
13. **Short.** A vertical cut of the opening hook with the same headline and large captions.
14. **Upload to YouTube** (`autotube/youtube.py`). Video, thumbnail, captions, tags packed to YouTube's limit,
    the Defence or Space playlist, and a first comment with a question for viewers. Then the Short, linking to
    the full video.
15. **Share on Facebook** (`autotube/facebook.py`), only when the two Facebook secrets exist: a link post, the
    Short as a Reel, and a comment on the Reel with the link. See section 8.
15a. **Post on Instagram** (`autotube/instagram.py`), only when Instagram is set up: the Short with a 3-second
    YouTube end card as a Reel on @dscognitionhub, a caption pointing to @dscognitionhub7968, and a first
    comment with the full video's link. Setup in README, "Instagram".
16. **Record.** `state/history.json`, the report, the metrics and the lessons are saved back to the repository.

## 3. The feedback loop

    publish -> measure -> daily report -> lessons -> next topic and script -> publish

**What is measured each day**, for every video and Short: views, views per day, likes, number of comments, and
the text of viewers' comments. When the YouTube login has the analytics permission it also reads average view
duration, the percentage of the video watched, subscribers gained, and (since 29 November 2026) where each
item's views came from (Shorts feed, home page, suggested, search) plus the channel's daily Shorts-feed views.
If the five newest Shorts that are a day old or more all have under 20 views while an older Short once passed
100, the report opens with a "SHORTS FEED STOPPED" warning and the lessons must answer it.

**The owner's cloned voice** (30 December 2026). The narration is spoken in a clone of the owner's voice: Chatterbox Multilingual (open source, MIT licence) runs on the GitHub runner itself from a 14-second clip of him (`assets/presenter/voice_reference.wav`), started once per run by `autotube/tts.py` through `tools/voice_worker.py` in its own Python environment (`.voice`). No key and no cost; a run takes longer (measured on the sample script: about 4 seconds of work per second of speech once the model is cached). Settings are under `voice_clone` in each channel's config. It replaces only the main narration voice; the English audio track on DS Cognition Hub keeps the stock voice. If the model does not install, does not answer, or gives sound of an implausible length twice, the rest of that run uses the stock voice, and the run's last log lines say how many segments each voice spoke. Short sentences are spoken together with a neighbour because the model rambles on very short requests. To check it for free: Actions, "Cloned voice check", Run workflow. It is an AI voice and is declared as one.

**HeyGen welcome** (6 December 2026). The welcome after the hook is now 4 seconds of the founder's HeyGen avatar and cloned voice, switched on for DS Cognition Hub (`video.presenter_intro: true`), with the HeyGen watermark left visible; Edge Cognition has none. It replaces the clip described next.

**The founder's real voice** (29 November 2026). A 3-second welcome in his own recorded voice, over his photo with his name and role, plays right after the opening hook of every full video (`video.presenter_intro`, `assets/presenter/01_welcome.mp4`). Its loudness is measured and matched to the narration, and it fades in and out.

**Face first in every Short** (`video.short_host`, since 29 November 2026). The presenter photo whose expression fits the story's emotion pops in large at the bottom right for the first 2.6 seconds of the Short, under the captions: viewers decide in about a second whether to keep watching, and the same face on Shorts and thumbnails makes the channel recognisable. Edge Cognition shows no face.

**Shorter full videos** (29 November 2026): DS Cognition Hub 360 words (was 440, which ran 3:51-5:09 while viewers stayed 0:41-1:18 whatever the length), Edge Cognition 440 (was 520). A larger share watched is what home-page and suggested traffic reward.

**One Short per story** (`video.shorts_per_video: 1`, both channels, since 29 November 2026). Three Shorts re-cut
from the same video meant four uploads a day; from 24 November the Shorts feed stopped testing new Shorts. The
Short now has its own title (subject and number) instead of repeating the full video's title.

**What is written**, all in the `state/` folder:

| File | What it is |
|---|---|
| `state/reports/YYYY-MM-DD.md` | The day's analysis in plain language: summary, yesterday's video, a table of numbers, observations, the lessons, anything dropped, one experiment, and what cannot be judged yet. |
| `state/lessons.json` | The lessons currently in force. This is exactly what the next script is told. |
| `state/metrics.csv` | One row per video per day. Open it in a spreadsheet to chart growth. |
| `state/posts/YYYY-MM-DD.md` | The ready-to-paste Facebook post, Reel caption and X post for that day's video. |
| `state/history.json` | Every published video: date, topic, category, title, thumbnail words, opening hook, the lessons and experiment that were applied, and the YouTube IDs. |

**How the lessons are used.** Lessons about topics go to the topic picker. All lessons, and the day's one
experiment, go to the script writer under the heading "Lessons from this channel's own results".

**Guard rails.** The analyst is told that small numbers are noise: below 300 total views or 8 videos it must mark
every lesson as low confidence and prefer keeping the format steady. A lesson can never override accuracy,
sourcing or attribution, and it may not recommend claims the facts do not support.

**Current limit.** Until the YouTube login is renewed with the analytics permission (section 9), the loop sees
views, likes and comments but not click-through rate or how long people watch. Click-through rate is only
visible in YouTube Studio, under a video's Analytics, Reach.

## 4. The video format: "3 सवाल"

1. **Cold open**, about 25 seconds: the most striking fact first, why it matters to India, the three questions,
   and one thing the viewer will learn near the end. No greeting.
2. **Presenter welcome**, about 5 seconds.
3. **सवाल 1/3**: what happened and how it works.
4. **सवाल 2/3**: where India stands, with a fair like-for-like comparison.
5. **सवाल 3/3**: what India should do next, only from named sources.
6. **Recap**: the title's question answered in one sentence, three takeaways, what to watch next, call to action.

Each question is built as setup, tension, payoff, and each new part opens with a one-line re-hook. Headings are
questions, so the chapter list in the description reads as a map of the video.

**Language.** Hinglish in Devanagari: simple Hindi grammar, with words like space, defence, launch, satellite,
technology and test kept in English. Formal Hindi words such as अंतरिक्ष, प्रक्षेपण and उपग्रह are not used in the
script. Thumbnail words are English capitals. Social posts are in English and say the video is in Hindi.

## 4a. English on the same video

The channel has YouTube's Advanced features, so one video can carry more than one language.

- **English subtitles**: built from the English script and uploaded automatically.
- **English title and description**: added automatically as a translation; viewers whose YouTube is set to
  English see them.
- **English audio track** (`audio_en.mp3`): an Indian-English narration fitted to the Hindi video's timing. The
  presenter clip keeps its own sound. YouTube does not allow attaching audio tracks automatically, so this is a
  manual step: on GitHub open Actions, the day's "Daily video" run, download the `english-audio` artifact and
  unzip it; in YouTube Studio open the video, Languages, Add language, English, Audio, Add, choose the file,
  Publish.
- Things to know: on-screen text and burned-in captions stay in Hinglish, and YouTube chooses the audio track
  from each viewer's language settings, so viewers with English settings will hear the English track first.
  Settings are under `english_dub` in `config.yaml`.

## 4b. The daily kit

Every run packs what a person needs for the manual steps into one download, the `daily-kit` artifact on the
run's page in GitHub Actions (kept 14 days): the Facebook post, the Reel caption with its link comment, the X
post, the full script in Hindi and English as plain text, `short.mp4` for the Facebook Reel, and `audio_en.mp3`
for the English audio track. The post texts are also saved in `state/posts/` and can be read and copied on
GitHub, including on a phone, without downloading anything.

## 5. Presenter and thumbnails

- `assets/presenter/*.mp4`: welcome clips, one per outfit. One is used per day in rotation. At present there is
  one clip (suit), trimmed to the first sentence.
- `assets/presenter/*.png`: cut-outs of the presenter for thumbnails. Three exist (29 November 2026), made with HeyGen from
  real photos of the founder with his approval: serious, surprised and sceptical, in a navy blazer. The
  thumbnail uses the one whose expression fits the title's emotion. Adding real photos in other clothes and expressions adds them to the rotation.
- The layout rotates through face right, left and centre, chest-up and close-up, with a slight tilt.
- Since 29 November 2026 the look follows the feeling of the thumbnail words (`video.thumbnail_emotion`). The packaging step names one of five emotions and the thumbnail changes with it: alarm (red key word, red glow at the edges), doubt (cool, desaturated photo, a giant yellow question mark behind the face), pride (warm saffron grade, saffron key word, a glow behind the face), rivalry (the photo split blue and red with a white line), curiosity (a dark spotlight vignette). The presenter photo is chosen to fit: a file name with `serious`, `surprised`, `doubt`, `smile` and so on is preferred for the matching emotion, and a smiling photo is never used on an alarm, doubt or rivalry thumbnail when another exists. Each video's emotion is saved in `state/history.json`.
- Each description states that the presenter is an AI avatar of the channel's founder.

## 6. Settings you can change (`config.yaml`)

| Setting | What it controls |
|---|---|
| `channel.niche`, `call_to_action`, `description_footer` | What the channel covers, the closing line, the text under every description |
| `languages` | Voice, speed and pitch. English is present but switched off. |
| `video.target_words` | Length of the script (750 words is about 7 minutes) |
| `video.presenter_intro`, `video.shorts` | Turn the welcome clip or the Short on or off |
| `youtube.privacy`, `youtube.playlists`, `youtube.base_tags` | Public or private upload, playlist names, tags added to every video |
| `feeds` | News sources |
| `evergreen_topics` | Standby topics for days without strong news |
| `models` | Which Claude models pick, write and check |

The start time is in `.github/workflows/daily-video.yml` (`cron`, in UTC).

## 7. Secrets (GitHub, Settings, Secrets and variables, Actions)

| Secret | Purpose | Status |
|---|---|---|
| `ANTHROPIC_API_KEY` | Research, writing, checking, analysis | Set |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | Uploading to YouTube | Set; see the expiry note in section 9 |
| `FB_PAGE_ID`, `FB_PAGE_TOKEN` | Posting to the Facebook Page (and to Instagram, when the token has the Instagram permissions) | Not set yet |
| `IG_ACCESS_TOKEN`, `IG_USER_ID` | Optional: a separate Instagram token / account ID | Not needed if the Page token covers Instagram |

Secrets are never written into the code, the logs or this document.

## 8. Facebook

The Meta developer app "DS Cognition Hub Publisher" (app ID 2354253458711186) exists and is published. Its privacy
policy is a public Google Doc. It has the permissions to post, read and comment on the Page.

Still to do: generate a long-lived Page token and add `FB_PAGE_TOKEN` and `FB_PAGE_ID` (428576724630693) as
secrets. During setup the app had only been granted two of the five permissions for the Page; the token must be
regenerated in Meta's Graph API Explorer with all five approved for DS_Cognition_Hub. Until then, post by hand:
one link post, and the Short as a Reel with the link in the first comment.

## 9. What needs a person, and known risks

**Every day**
- Share the new video link on Facebook, X, Telegram and WhatsApp in the first hour.
- Pin the automatic first comment in YouTube Studio, and reply to viewers' comments.
- Watch the video once to check quality.

**Soon**
- **YouTube login expiry.** The Google app is in "Testing", so the login stops working about 7 days after it was
  created (around 22 November 2026). Publishing the Google app, or renewing the token with
  `get_youtube_token.py`, fixes it. The renewal should include the analytics permission (already in that script)
  and the "YouTube Analytics API" must be switched on in the Google Cloud project.
- **Facebook token**, section 8.
- **New photos and a real welcome clip.** Eight to ten photos in different clothes and expressions, and a
  5-second phone recording of the welcome, would replace the AI clip (the thumbnail cut-outs are real since 29 Nov).

**Known risks**
- GitHub's scheduler did not start the run on 17 November; it was started by hand. A late scheduled start now
  skips if a video already went out that day.
- Wikimedia sometimes refuses picture downloads; affected segments reuse a neighbouring photo.
- YouTube does not pay channels it judges to be mass-produced AI content. A real face and voice, original
  structure and sourced facts reduce that risk; a fully automated channel is closer to the line.
- End screens cannot be set automatically. Set a default in Studio under Settings, Upload defaults.

## 10. Costs

- GitHub Actions: about 30 minutes a day, within the free allowance for a private repository.
- Anthropic API: the main running cost, a few model calls per video including the daily analysis.
  From 29 Dec 2026 every run logs "API cost of this run: $..." and adds a row to `state/costs.csv`
  (`state/edge/costs.csv` for Edge Cognition): calls, web searches, tokens and dollars, worked out from
  `models.prices` in the settings. A model with no price there is counted as "not priced" and left out of the
  total, so update `models.prices` when a model or a price changes. The Anthropic Console's usage page is the
  bill; this record is the per-video breakdown.
- Voice, pictures, YouTube and Facebook access: free.
- ImagineArt (avatar): a monthly plan was bought once to make the welcome clip; cancel it if not continuing.

## 11. Running things by hand

On GitHub, open Actions, choose the workflow, and click "Run workflow".

- **Daily video**: `dry_run` makes the whole video without uploading; `topic` forces a subject.
- **Channel setup**: re-applies the channel description, banner, playlists and tags; `task = links` only fixes
  the X link in descriptions. It replaces the live description with the one in this repository;
  `docs/PROFILE_TEXT.md` says where each profile text lives and how to change it.

## 12. Where to look when something goes wrong

| Symptom | Where to look |
|---|---|
| No video today | Actions tab: did "Daily video" run, and is it red? Open it and read the last lines of the log. |
| Run failed at upload | Most likely the YouTube login expired, section 9. |
| Video has few pictures | Log lines "image download failed"; Wikimedia was refusing requests. |
| Strange thumbnail words or picture | `state/history.json` shows the words chosen; the rules are in `research.py`. |
| What did it learn? | The latest file in `state/reports/`. |

## 13. Record of decisions

| Date | Decision |
|---|---|
| 15 Nov 2026 | Daily long-form videos, fully public without review. |
| 16 Nov | Hindi only. Defence and space news from India's point of view. |
| 16 Nov | Presenter: AI avatar from the owner's photo with a cloned voice; later trimmed to a 5-second welcome. |
| 16 Nov | Fixed "3 सवाल" format, question headings, progress chip, after research on viewer retention. |
| 16 Nov | Hinglish instead of formal Hindi; English capitals on thumbnails. |
| 16 Nov | Shorts added. India-first topic choice. Defence and space on alternate days with separate playlists. |
| 16 Nov | No background music, for credibility. |
| 17 Nov | Publishing time moved to about 19:30 IST. |
| 20 Nov | Both channels now start at 18:30 IST (13:00 UTC); Edge Cognition is also started when each DS Cognition Hub run finishes. |
| 21 Nov | Fixed release at 18:30 IST on both channels: runs start about 16:40 IST, YouTube publishes at 18:30, Facebook and Instagram follow once it is public. |
| 17 Nov | Thumbnail words must name the subject; the first photo must show the subject from outside. |
| 17 Nov | Separate X account @DSCognitionHub; all links moved to it. |
| 17 Nov | Stay Hindi-only for two to three weeks before judging language; no English dub yet. |
| 18 Nov | Facebook auto-posting built; waiting for the Page token. |
| 18 Nov | Daily analysis report and feedback loop added. |
| 18 Nov | Advanced features approved. English subtitles, English title and description, and an English audio file added to each run. |


## Shorts per video (added 18 Nov 2026)

Each run now makes up to `video.shorts_per_video` Shorts (default 3): the cold open, uploaded right after the
video, and the first segment of question 1 and question 2 (12 to 58 seconds each). The question Shorts are uploaded
as private with a publish time of 08:00 and 12:30 IST the next day, so the channel shows activity between two
evening videos. Since June 2026 uploads have their own YouTube allowance (100 a day per Google project, 1 unit each), so the
number of Shorts is a content choice, not a quota limit.
History keys: `hi_short`, `hi_short2`, `hi_short3`.

## YouTube login (changed 18 Nov 2026)

The Google OAuth app "DS Cognition Hub AutoTube" is now "In production" (it was "Testing", where a login lasts only
7 days). A login made after this change does not expire on a timer. The YouTube Analytics API is enabled, and
`get_youtube_token.py` asks for the analytics scope, which the daily analysis needs for watch time and retention.
Renew: `python get_youtube_token.py client_secret.json --save` (or without --save, then paste YT_REFRESH_TOKEN into
the repository secret). Google shows a "Google hasn't verified this app" page: Advanced -> Go to DS Cognition Hub
AutoTube. That is expected for a private app with under 100 users.

## Daily start

GitHub's own timer is unreliable (17 Nov: it fired 8.5 hours late). A scheduled task on Claude's side checks both
channels every day at 17:33 IST and starts any workflow that has not started since 16:00 IST; a start at 17:33 still
finishes before the 18:30 release. Scheduled GitHub runs skip
themselves if a video went out in the last 16 hours, so a late timer cannot publish a second video.


## Shorter videos and a faster opening (18 Nov 2026)

First retention data: viewers watched 23% of the Hindi Starship video (110 s) and 12.6% of the English one (52 s).
Changes: target length 580 words (about 4 to 5 minutes, was 750), 7-8 segments, cold open max 55 words with the
key fact spoken in the first 8 seconds, no lead-in sentences, recap max 70 words. The AI welcome clip is switched
off (`video.presenter_intro: false`) until a real recording replaces it; the presenter stays on the thumbnails.
Review rule: when average view percentage passes 40% for a week, raise `video.target_words` again.

## Packaging step: title and thumbnail words (18 Nov 2026)

After the fact-check, `research.package()` writes six title + thumbnail pairs from different angles (rival gap,
surprising number, unanswered why, deadline, meaning for an ordinary Indian, free choice), scores each for
"would a curious viewer tap this" and "does the video keep this promise", and keeps the highest click score among
options with a promise score of 9 or 10. It only reads the fact-checked script, so it cannot add a fact. All six
options and the reason are saved in `report.json` under `packaging`. If the step fails, the writer's own title is
used. Banned: promises the video does not keep, "shocking/exposed" wording, invented conflict.

## Real footage, fact-first check, stronger Shorts (18 Nov 2026)

Finding on 18 Nov: Shorts brought nearly all views (136 in 48 hours) while the long video got 4 impressions, and
the videos were still-image slideshows.

- **Footage** (`video.footage`, `video.max_clips`): `visuals.find_clips()` searches NASA (public domain) and
  Wikimedia Commons (free licences only) for video, `research.choose_clips()` keeps only footage that shows the
  subject (no interviews or press conferences; "nothing" is an allowed answer), and up to five source clips are cut
  into silent 9-second pieces. In a segment, footage and stills alternate, footage first. Shorts use the same clips.
  Credits go on screen and into the description. If the step fails, the video is made from stills as before.
- **Fact-first opening**: `research.fix_opening()` checks the cold open in English (before the fact-check) and in
  Hinglish (after translation). The first sentence must be a statement, not a question, and must not begin with
  "imagine / सोचिए / अगर / दोस्तों" and the like; the English one must contain a number. A failing opening is
  rewritten up to twice from facts already in the script.
- **Shorts**: pictures change every 4 seconds instead of 5, and footage is used when available.

## DVIDS footage and AI-content compliance (18 Nov 2026)

- **DVIDS** (`visuals.dvids_videos`): U.S. military B-roll, searched before NASA and Commons. Needs the
  `DVIDS_API_KEY` repository secret (free account at dvidshub.net, then an API key at api.dvidshub.net; if the key
  is tied to an origin, set repository variable `DVIDS_ORIGIN` to that site). Without the secret the source is
  skipped silently. Only B-Roll category, 16:9, 8s-15min; the ~720p rendition is downloaded, never the original.
  DVIDS terms: free for commercial use, attribution required (we credit "U.S. <branch> video by <name> / DVIDS" on
  screen and in the description), and the description carries the DoD no-endorsement line whenever DVIDS footage
  is used. DVIDS content is U.S. government work (public domain unless marked otherwise).
- **YouTube AI rules**: every upload has always set `status.containsSyntheticMedia: true` (the "altered or
  synthetic content" disclosure; config `youtube.contains_synthetic_media`). YouTube states the label does not
  affect reach or monetisation; what is penalised is realistic AI content left undisclosed. The description footer
  now carries a transparency note (AI narration; since 30 Dec 2026 it says the facts are checked by a second AI pass, which is what happens: nobody reads a script before it is published). The AI welcome clip is off. For
  monetisation, the risk to manage is the "repetitious content" policy: real footage, cited sources and the
  presenter's own recordings are the mitigations.

## Scheduler reliability (19 Nov 2026)

GitHub's cron fired about 8 hours late on both 17 and 18 Nov (a GitHub-side delay; the late runs skipped
themselves via the 16-hour guard). Three layers now ensure one on-time video:
1. cron 11:11 UTC (16:41 IST), 2. second cron 11:37 UTC (17:07 IST), 3. Claude's scheduled check at 17:33 IST
(starts a workflow only if it has no run since 10:30 UTC that day). Since 21 Nov both channels release at 18:30 IST
(see "Daily start"). Edge Cognition has its own two timers (11:13 and 11:39 UTC) and is also started
whenever a DS Cognition Hub run finishes. The `concurrency: daily-video` group serialises runs and the guard makes any
extra scheduled run exit without publishing, so no combination can publish twice. On 18 Nov layer 3 published the
video at 19:25 IST.

## Second channel: Edge Cognition (added 19 Nov 2026)

The same pipeline now runs a second, separate channel: https://www.youtube.com/@EdgeCognition. It is in English, for
a worldwide audience, about AI inside machines: self-driving and software-defined vehicles, robots, edge-AI chips
and embedded software, and farm and industrial machines. Nothing about DS Cognition Hub changed: its prompts,
settings file, records and daily kit were checked to be identical before and after.

**How a channel is selected.** `python run.py --channel edge` (or the environment variable `AUTOTUBE_CHANNEL=edge`)
loads `channels/edge.yaml` instead of `config.yaml` and keeps that channel's records in `state/edge/`. With no
channel given, everything is DS Cognition Hub as before.

| What | DS Cognition Hub | Edge Cognition |
|---|---|---|
| Settings | `config.yaml` | `channels/edge.yaml` (also holds this channel's prompts) |
| Records | `state/` | `state/edge/` |
| Workflow | Daily video, starts 16:41 IST, released 18:30 IST | Daily video (Edge Cognition), starts 16:43 IST, released 18:30 IST |
| Language and voice | Hinglish, hi-IN-MadhurNeural | English, en-US-AndrewNeural |
| Format | "3 सवाल" | "3 Levels" |
| YouTube login secret | `YT_REFRESH_TOKEN` | `YT_REFRESH_TOKEN_EDGE` |

**The format: "3 Levels".** One story, told three times, one step deeper each time, so every kind of viewer has a
part made for them: Level 1, the simple version (no jargon, one everyday comparison); Level 2, how it actually
works (sense, decide, act, each term explained once); Level 3, the engineer's view (chip, sensors, latency, power,
safety standard, cost, what is not disclosed or not proven). Cold open with the striking number first, recap with
one takeaway per level. The on-screen chip reads "Level 2/3". Fact rules are the same as on DS Cognition Hub, with
one addition: a company's claim about its own product is always attributed, and a plan is never told as done.

**News sources.** Seven Google News searches that mirror the owner's Google Alerts (physical AI, robot models,
self-driving, car software, edge AI, embedded, farm autonomy), plus The Robot Report, IEEE Spectrum, NVIDIA Blog,
Embedded.com, EE Times, CNX Software, Electrek, Ars Technica, TechCrunch and Future Farming. Search feeds bring
off-topic matches, so `exclude_keywords` drops share-price and market-report items and the topic picker is told to
reject accidental word matches. A real Google Alert can be added too: set its "Deliver to" to "RSS feed" in
google.com/alerts and paste the feed address under `feeds`. To see what the feeds return without making a video:
Actions, "Daily video (Edge Cognition)", Run workflow, tick `check_feeds` (free).

**To switch it on** (once, on the owner's computer):

    cd ~/dscognition-autotube && git pull
    python get_youtube_token.py "E:/client_secret.json.json" --channel edge --save

In the browser choose the Google account that owns Edge Cognition, then the Edge Cognition channel, and tick every
box. The script must print `Correct channel.` It stores `YT_CLIENT_ID_EDGE`, `YT_CLIENT_SECRET_EDGE` and
`YT_REFRESH_TOKEN_EDGE`. Until that secret exists, the scheduled run stops at its first step and spends nothing.

**Wrong-channel protection.** `channels/edge.yaml` names the handle `@EdgeCognition`. Before any paid step, and
before channel setup, the login is checked against it; a login for another channel stops the run with nothing
uploaded. The setup workflow never falls back from one channel's login to the other's.

**Shorts and the YouTube allowance.** Both channels share one Google project. Since June 1, 2026 YouTube bills
uploads (videos.insert) to their own bucket: 100 uploads a day per project, 1 unit each. Everything else
(thumbnails, captions, playlists, comments) shares 10,000 units a day; both channels together use about 1,300.
So Edge Cognition makes three Shorts a day too (`video.shorts: true`), and each one is also posted on its Facebook
Page as a Reel (the question Shorts scheduled at their YouTube times).

**Still manual / not done.** Channel description and keywords: Actions, "Channel setup", channel = `edge`
(this replaces what the channel has now; there is no banner for this channel yet). Facebook: its own Page (see README). No Claude-side evening check yet; GitHub's two timers are the only start.

**Running it by hand.** Actions, "Daily video (Edge Cognition)", Run workflow. `dry_run` is ticked by default
there: it makes the whole video and keeps it as a download without uploading. Untick it to publish.

## Edge Cognition: first video, channel art, thumbnails (19 Nov 2026)

- First public video: https://youtu.be/RnYT_5CYe_U (Waymo recall and freeway ban).
- Channel art is in `assets/channel/edge/`: `channel_banner.jpg` is applied by the "Channel setup" workflow
  (channel = `edge`, task = `branding` or `all`); `channel_profile_picture.png` must be uploaded by hand in
  YouTube Studio, Customization, because the API cannot set a profile picture.
- Custom thumbnails need a phone-verified channel (youtube.com/verify). Until then the upload still succeeds and
  YouTube shows a frame from the video. After verifying, run "Channel setup" with channel = `edge` and task =
  `thumbs` to put the designed thumbnail on the last five videos.
- CNX Software's feed refuses GitHub's servers (403) and was removed.

## Weekly programme, series, value check and distribution drafts (4 Dec 2026)

**Why.** After about 18 days of one news video a day, DS Cognition Hub had 33 subscribers from 66 uploads and
Edge Cognition had 1 from 42. Shorts brought viewers (up to 1,200 each) who did not watch the long video (3-129
views) or subscribe; every upload had the same shape; and almost none showed what the channels exist for: the
opportunity in the field. The one viewer comment on Edge Cognition was "Ai slop". The full review is in the
Claude doc "DS Cognition Hub & Edge Cognition: Reach Analysis and Growth Plan".

**What changed.**

| Part | Before | Now |
|---|---|---|
| Cadence | One long video and one Short every day, per channel | A weekly programme (`programme.week` in each settings file): DS Mon news, Wed Bharat ke Builders, Fri news, Sun Mauka; Edge Tue news, Thu Run It Yourself, Sat Firmware to Edge AI. Other days: the run measures the channel, writes the daily report and stops |
| Formats | One fixed format | `formats` in the settings file. A series has its own topic list (each used once, then the day falls back to news), research angle, three part-questions and playlist. The three-part shape is kept, so chips, chapters and Shorts work unchanged (`autotube/programme.py`) |
| DS news script | Q3 = what India should do next | Q3 = the attributed next step, then the opportunity: the Indian companies, startups and schemes in the evidence and the skills that work needs. The research step collects a fifth group of facts, THE OPPORTUNITY |
| Edge subject | AI inside any machine, mostly robotaxi and humanoid news | AI that runs on the device: local LLMs, on-device models, edge chips and boards, embedded software. A car or robot story qualifies only when the news is what runs on board. General car and farm feeds removed, an edge-boards search added |
| Before publishing | Fact-check only | Fact-check, then a value check (`research.value_check`): the checker model scores takeaway, opportunity, density, freshness and engagement (added 5 Dec 2026: is there a real person or example carrying it, are its questions answered, are terms explained) from 1 to 5. A first draft averaging under `video.min_value` (3.5), or under `video.min_part` (4) on any one score, is rewritten once with the reviewer's notes, and the better draft is used. It never stops a fact-checked video. Scores are saved in `report.json` and in the history (`value_score`) |
| Analysis | Compared views, mostly of Shorts | Judges in this order: subscribers gained per long video, share watched, viewer comments, long-video views from Browse, Suggested and Search, then Short views. Compares formats once each has 3 long videos, checks whether value scores go with results, and reads impressions and click-through rate when the Analytics API offers them |
| Sharing | Facebook post and Reel, Instagram Reel, X text | The same, with three distinct hashtags, plus drafts in the daily kit and `state/posts/DATE.md`: a LinkedIn post, a Telegram message, six carousel slides and a community post (`research.distribution`). Telegram is posted automatically when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (`TELEGRAM_CHAT_ID_EDGE`) are set |

**Controls.**

- Change the days: `programme.week`. Delete the `programme` block to go back to a news video every day.
- Add episodes: add lines to a series' `topics`. When a list is used up the log says so and that day is news.
- Start one by hand whatever the weekday: Actions, the channel's workflow, Run workflow, `format` = a key under
  `formats` (for example `builders`), optionally with a `topic`.
- Switch the value check off: `video.value_check: false`. Make it stricter or looser: `video.min_value`.
- Switch the drafts off: `distribution.enabled: false`.
- Check the logic without any API call: `python tests/test_programme.py` and `python tests/test_programme.py edge`.

**What the pipeline cannot do, and a person should.** The founder's own voice and face, real bench tests and
measurements for Edge Cognition, interviews with founders, replies to comments, and posting the LinkedIn and
community drafts under his own name. These are what turn viewers into subscribers; the series give them a place.

**How to judge it.** Give the programme four weeks, then compare the series on subscribers gained per long
video and share watched (the daily report does this). Keep the two strongest series and replace the weakest.

## Review against "The New Rules of Faceless YouTube" (6 Dec 2026)

The owner asked for both channels to be checked against a video on what YouTube now rewards from faceless
channels. The full review, rule by rule, is in `docs/FACELESS_RULES_REVIEW.md`. What changed in the pipeline:

| Part | Before | Now |
|---|---|---|
| Tags | About 30 per upload, many near-duplicates; generic tags on every Edge Short | At most `youtube.max_tags` (12), the most specific first; standing tags and hashtags cut to ones true for every video; no generic Shorts tags |
| Series | Each episode stood alone | The script is told its episode number and the next episode's subject, and the recap hands the viewer on to it (`programme.episode`) |
| Titles | The packaging step did not see earlier titles, and nearly all had one sentence shape | On news days it is shown the latest eight and must vary the shape (`research.title_history`); a series title keeps its own rule |
| Length | Every video about 3 minutes | Unchanged. A series can set its own length (`target_words` under its entry in `formats`), but a 6-minute dry run of Bharat ke Builders scored 3.2 out of 5 on the value check, so it is switched off |

Not changed, and why: the voice (needs the owner's recording and a provider; section 4 of the review).

## Source grades and spoken sources (6 Dec 2026)

Scripts were reading web addresses aloud ("per jacar.es") and resting headline numbers on sites no viewer can
weigh. Sources are now graded primary, established or other; the cold open, the on-screen numbers and the title
may only rest on the first two; no web address is spoken; and a first draft that says one goes back to the editor
once. The lists are `official_domains` and `known_outlets` in each settings file. Full description, and how to
keep the lists right: `docs/SOURCES.md`.

## Videos that do not all look alike, and a publishing floor (6 Dec 2026)

From a second video on what marks a channel as mass-produced; the mark-by-mark review is section 8 of
`docs/FACELESS_RULES_REVIEW.md`.

| Part | Before | Now |
|---|---|---|
| Closing line | One sentence, word for word, in every video | One of five per channel (`channel.call_to_actions`) |
| Length | 360 or 440 words every time | Chosen per video inside `video.target_words_range` |
| Recap | Always the answer and three takeaways | Three shapes (`programme.RECAPS`) |
| Point of view | None: sourced facts only | "Our read:" once per script, with the strongest point against it; or the owner's own words through the workflow input `take` |
| Thumbnail | Words always at the top; on Edge Cognition always top-left | Top or bottom, and left, right or centred without a face |
| Before publishing | The value check never stopped a video | `video.publish_floor` (3.0 out of 5): a scheduled run below it publishes nothing that day. Dry runs, forced topics and runs with `force` ticked still go through. Set it to 0 to switch it off |


## Edge Cognition: shorter cold open (10 Dec 2026)

Edge Cognition's cold open is now at most 40 words (was 55) and no longer speaks the "Three levels: ..." roadmap;
the on-screen level chips already show it. This is the rule DS Cognition Hub has used since its 55-word openings
ran 26-31 seconds and 30-40% of viewers had left by second 10. The opening rewrite (`research.fix_opening`) now
asks for 40 words in English too (Hinglish keeps 55, because it needs more words for the same sentence).
The setting is the SEGMENT PLAN in `channels/edge.yaml`. Edge videos still have 5 to 15 views each, so judge this
only on long videos with more than 30 views, as the daily report already does.

## The subscribe line on Shorts (10 Dec 2026)

Every Short shows two lines at the bottom: where the full video is, and a subscribe line. The subscribe line said
"रोज़ शाम 6:30" on DS Cognition Hub and "new video every day" on Edge Cognition. Neither has been true since the
weekly programme began on 4 Dec (four and three videos a week). It now says what the channel is, and is a setting:
`video.short_subscribe_line` in each settings file (one text, or one per language). Reason: in the 28 days to
9 Dec the Shorts feed gave DS Cognition Hub 7,274 views and the channel gained 16 subscribers, so the line a
passing viewer sees should give a reason to subscribe. Judge it by subscribers gained from Shorts, not Short views.

## The owner's take, written for him (10 Dec 2026)

Each script already ended with one judgment in the channel's voice ("Our read: ...") and the strongest point
against it. The owner asked for that view to be given in his name, since he cannot know each day's subject in
advance. With `video.owner_voice: true` (now on for both channels) the script says it as "My take: ...": the
judgment, the one spoken fact it rests on, and what an embedded-software engineer would notice, written from
`channel.owner_profile`. The limits are unchanged: no new fact, no prediction, no number, no praise or blame of a
person, party, government or country, and the fact-check still deletes a take that smuggles in a claim. It never
claims an experience, job or credential for him. He does not see the take before it is published; to stop that,
set `owner_voice: false`. His own words (workflow input `take`) still replace it for that video. The closing line
"Disagree with our read?" became "Disagree with that take?" so it fits either voice.
Not yet seen in a real script: the first check is the next video on each channel (or a dry run).

## The take closes the video (15 Dec 2026)

The take was one line in the last segment before the recap, and the recap that followed went back to facts. The
owner watched the videos and still felt the opinion was the missing part. It now sits in the recap, after the
takeaways and the step to watch and right before the call to action, so it is the last thing said before the
closing line (`research.VIEW_PLACE`, used by all three forms: "Our read:", the written-for-him "My take:" and his
own words). It may add up to 50 words to the recap's limit, and it is said only once. The limits on what a take
may claim are unchanged. First check: the next video on each channel.

## YouTube, Facebook and Instagram working together (10 Dec 2026)

What already ran: after each video goes public, the run publishes a Facebook link post, the Short as a Facebook
Reel and as an Instagram Reel (each with an end card naming the YouTube channel), and a comment with the link.
What was missing, and is added:

- **Links the other way.** Every YouTube description now links to the channel's Instagram and Facebook
  (`channel.description_footer`; Edge Cognition had no social links at all, DS Cognition Hub lacked Instagram).
- **A measure.** Nothing showed whether Facebook and Instagram send anyone to YouTube. The daily report now has
  "Views from outside YouTube (last 28 days)" by site (`analysis._external`, from YouTube Analytics), and the
  analysis must say in one observation what Facebook and Instagram sent. On 10 Dec, YouTube Studio showed 11
  external views in 28 days for DS Cognition Hub and 5 for Edge Cognition, so the starting point is close to zero.

Still by hand (the run cannot do them): the link in each Instagram bio must be the YouTube channel, because links
in Instagram captions and comments cannot be clicked; and the YouTube handle `@dscognitionhub7968`, which the end
cards ask Reel viewers to look up, is hard to type next to Instagram's `dscognitionhub`.


## Engineer ka Raasta (29 Dec 2026)

A series on DS Cognition Hub built on the route the owner took himself: engineering college in Ahmedabad, three
years in industry, a master's in the US, internships, an embedded-software job. Each episode is a sourced guide
that ends with one step the viewer can take this week; his own path is the worked example, limited to the facts
listed in the format's `brief` (`formats.raasta` in `config.yaml`). Nothing about his life may be invented, and his
employers are not named.

It is not in the weekly programme. Start it by hand with "Render only" ticked (Actions, Daily video, Run workflow,
format: `raasta`), read the script in the run's saved files, and publish by running it again without the tick. Add
it to `programme.week` only when the owner is happy with how his story is told. It is made to be narrated in his
own recorded voice when that step exists; until then it uses the channel's usual voice.

The week itself went from four long videos to two on the same day (Wednesday "Bharat ke Builders", Sunday "Mauka");
the two news days are off.


## No video without pictures (31 Dec 2026)

The Jetson Orin Nano Super guide was published as text on a plain background: 0 pictures in 8 segments. The searches
were for the exact board, and Wikimedia Commons had three files under that name, all of another maker's box. The
picker is told to prefer none to a wrong photo, and nothing checked the result.

- **A second, wider search.** Segments left empty are searched again under shorter and broader names ("Nvidia Jetson":
  27 files). These photos may show a relative of the subject, so each carries its own title on screen: "Shown:
  NVIDIA Jetson Nano Developer Kit | credit". In a guide (`guide: true`), when the model accepts too few, results whose title
  carries the product's name are used. On the news and DS Cognition Hub formats only accepted photos are used,
  because a wrong missile or rocket misleads.
- **A gate.** With fewer than `video.min_pictures` (4) different photos and clips the video is not published. It is
  checked before narration, but after the script, so the script's API cost is still spent. A topic held back
  twice is dropped, as with the publishing floor. Dry runs and forced runs go on.
- **An alert.** `autotube/alert.py`: Telegram if set up, otherwise an issue in this repository, which GitHub emails.
- **Labels.** The large on-screen figure was cut at 18 characters. It is now made smaller, then cut between words.
- **Guides: use before numbers.** Both Edge Cognition guide series open with what the viewer can do, and a segment with
  more than three figures (five in part 3) goes back to the editor once.
