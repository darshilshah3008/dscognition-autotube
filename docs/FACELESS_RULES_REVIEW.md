# Review against "The New Rules of Faceless YouTube" (6 Dec 2026)

The owner asked for both channels to be checked against this video and for the repository to be corrected so the
channels reach more people and do not read as AI slop.

- Video: "The New Rules of Faceless YouTube Are Here (GET READY NOW)", Learn with Lukas, 4 Dec 2026, 12:48,
  https://www.youtube.com/watch?v=GUm1e8nfppM
- Read from its transcript on 6 Dec 2026.
- The channels' numbers below are from `state/reports/2026-12-05.md` and `state/edge/reports/2026-12-05.md`.

**How far to trust the video.** Its maker sells a YouTube course, and the video ends in a pitch for it. Four of
its factual claims match what YouTube itself has published as far as I know (the "inauthentic content"
monetisation rule, automatic dubbing, tags playing a minimal role, TV being the main screen in the US), but I did
not re-check them on 6 Dec. The rest is one creator's advice. Where it disagrees with this channel's own
numbers, the numbers win, and this page says so.

## 1. Where the channels stand

| | DS Cognition Hub | Edge Cognition |
|---|---|---|
| Subscribers | 34 | 1 |
| Channel views | 8,366 | 1,040 |
| Long videos | 22, with 5-166 views each | 18, with 0-214 views each |
| Time watched per long video | 12-81 seconds | 3-100 seconds |
| Long videos that gained a subscriber | 2 of 22 | 0 of 18 |
| Where views come from | Shorts feed, in bursts (up to 1,200 a Short) | Search, a few a day |

One viewer comment on Edge Cognition reads "Ai slop" (recorded in `docs/SYSTEM.md`, 4 Dec).

The problem is not that nobody is shown the videos. On DS Cognition Hub thousands of people saw a Short and did
not come back. People who arrive do not find a reason to stay or subscribe. That is the problem the video's
rules are about.

## 2. The eight rules, against what the pipeline does

| # | The video's rule | What the pipeline does now | Verdict | What changed on 6 Dec |
|---|---|---|---|---|
| 1 | Be unique or be ignored: a recognisable voice, opinions and character | Fixed, recognisable formats and colours. Stock Microsoft voices (`hi-IN-MadhurNeural`, `en-US-AndrewNeural`) that many automated channels use. Nearly every title has the same sentence shape. The founder's welcome clip is off; Edge shows no person at all | **Weakest point** | Titles: the packaging step now sees the latest titles and must vary the shape. The voice and the founder's presence need the owner (section 4) |
| 2 | Make videos for TV, not only the phone | 1920x1080 at 30 fps. Photos must be at least 1,000 pixels wide and are enlarged; footage is taken at about 720p | Acceptable | Nothing. Sharper source pictures would cost more failed picture searches |
| 3 | Go long form (8 minutes and more), documentary style | About 3 minutes (360 and 440 words), cut on 29 Nov because viewers stayed 41-78 seconds whatever the length | **The channel's numbers disagree with the video for news; the rule fits the series** | One series, Bharat ke Builders, is made at about 6 minutes as a four-episode test. See section 3 |
| 4 | Do not copy your own niche; borrow what works from other niches | DS news topics are steered toward India against China or Pakistan, which is what every large Hindi defence channel makes. The series added on 4 Dec (Bharat ke Builders, Mauka, Run It Yourself, Firmware to Edge AI) are the part nobody else makes | Partly done | Title shapes, as in rule 1 |
| 5 | Build a show, not a channel | Weekly programme with four series since 4 Dec, each with its own playlist | Done, but each episode stood alone | Each series script is now told its episode number and what the next episode is about, and the recap hands the viewer on to it. The number is saved in the history |
| 6 | Go global with automatic dubbing | DS: English subtitles, title and description automatically; an English audio track that a person must attach by hand. Edge: nothing | Not used | Nothing in code: this is a switch in YouTube Studio (section 4) |
| 7 | Use AI for quality, not quantity | Cut on 4 Dec from 7 long videos a week to 4 (DS) and 3 (Edge), with a value check before publishing | Done | Nothing. Note that on 5 Dec two Edge videos went out and DS published on a day the programme marks as off; runs started by hand bypass the programme |
| 8 | Stop spending effort on tags and SEO | About 30 tags on every upload, many near-duplicates; five standing tags on every Edge upload that were no longer true ("robotics news" on a TinyML lesson); eight generic tags ("shorts", "tech news", "future technology") pushed onto every Edge Short | **Looked automated** | At most 12 tags per upload, the most specific first. Standing tags cut to ones that are true for every video. Generic Shorts tags and generic hashtags removed. The script is asked for 10-12 tags, not 28-32 |

## 3. Length: a test on one series, not a new default

The video says to make videos of 8 minutes and more. This channel tried longer videos first: 4 to 5 minutes, and
viewers left after 41 to 78 seconds whatever the length. A longer video does not hold a viewer who leaves in the
first minute; it only lowers the share watched. Mid-roll adverts, the video's main argument for 8 minutes, need a
monetised channel, which needs 1,000 subscribers first. So the news videos stay at about 3 minutes.

Where the rule does fit is the series. A company's story cannot be told in 3 minutes, and a documentary-style
episode is the kind of video people sit down for. So one series is now made longer, as a test:

| | |
|---|---|
| Series | Bharat ke Builders (DS Cognition Hub, Wednesdays) |
| Length | About 700 words, about 6 minutes, in 11-13 segments (`target_words`, `segments`, `segment_words` under `formats.builders` in `config.yaml`) |
| What the script is told | Tell it as a story in the order it happened; every segment adds something new; never pad; write shorter if the facts run out |
| How long | Four episodes: 9, 16, 23 and 30 December 2026 |
| Judge it on | Seconds watched and subscribers gained per episode, against the 3-minute videos. Not the percentage watched, which falls on any longer video |
| To end it | Delete the three lines under `formats.builders` |

DS Cognition Hub was chosen over Edge Cognition because its long videos get more views (5-166 against 0-69 for
most of Edge's), so four episodes say more.

## 4. What the repository cannot fix

These matter more than anything in section 2, in this order.

1. **The voice.** A stock text-to-speech voice is the first thing a viewer recognises as automated, usually
   within seconds. The owner's own voice, recorded or cloned with his consent from his own recording, is the
   single change most likely to remove the "AI slop" reaction. The pipeline can take another voice provider;
   it needs the provider's key and a decision on cost.
2. **The owner on screen and in the comments.** The welcome clip is waiting for a re-recorded line
   (`video.presenter_intro`). Replies to comments, and the LinkedIn and community drafts posted under his own
   name, are already listed in `docs/SYSTEM.md` as the things that turn viewers into subscribers.
3. **Something only this channel has.** For Edge Cognition: one real measurement on the owner's own board or
   laptop per "Run It Yourself" episode. For DS Cognition Hub: one sentence of the owner's own view as an
   embedded engineer. Neither can be written by the pipeline without inventing it.
4. **Automatic dubbing.** In YouTube Studio, check whether automatic dubbing is offered for each channel (it is
   under the upload defaults, in the advanced settings) and switch it on. If it is on for DS Cognition Hub, the
   hand-attached English audio track is no longer needed.
5. **Keep to the programme.** A run started by hand publishes whatever the weekday. Four good videos a week is
   the plan; extra ones bring back the pattern the programme was written to end.

## 5. How to judge these changes

Give it four weeks from 6 Dec 2026 and read the daily report for:

- subscribers gained per long video (the report's first measure);
- seconds watched per long video;
- on series episodes, whether viewers of one episode watch another (playlist views in YouTube Studio).

Tags and title shapes are not expected to move views on their own. They remove marks of automation; the reach
comes from sections 3 and 4.

## 6. Where the changes are

| Change | File |
|---|---|
| Tag cap `youtube.max_tags`, standing tags, hashtags, Shorts tags | `config.yaml`, `channels/edge.yaml`, `autotube/youtube.py` (`_tags`) |
| Script asked for 10-12 tags | `autotube/research.py`, `channels/edge.yaml` |
| Episode number and next-episode hand-off | `autotube/programme.py` (`episode`, `writer_block`), `run.py` |
| Latest titles shown to the packaging step | `autotube/research.py` (`title_history`), `run.py` |
| Length test on one series | `config.yaml` (`formats.builders`), `autotube/programme.py` (`length`, `writer_block`), `autotube/research.py` (`write_script`) |
| Checks, no API calls | `tests/test_programme.py` (`test_upload_tags`, `test_episode`, `test_length`, `test_title_history`) |

To undo the tag cap, remove `max_tags` from the settings file. The other changes only alter what the model is
told; they cannot stop a video.
