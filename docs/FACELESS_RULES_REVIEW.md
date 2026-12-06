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
| 1 | Be unique or be ignored: a recognisable voice, opinions and character | Fixed, recognisable formats and colours. Stock Microsoft voices (`hi-IN-MadhurNeural`, `en-US-AndrewNeural`) that many automated channels use. Nearly every title has the same sentence shape. The founder's welcome clip is off; Edge shows no person at all | **Weakest point** | News titles: the packaging step now sees the latest titles and must vary the shape (a series title keeps its own rule). The voice and the founder's presence need the owner (section 4) |
| 2 | Make videos for TV, not only the phone | 1920x1080 at 30 fps. Photos must be at least 1,000 pixels wide and are enlarged; footage is taken at about 720p | Acceptable | Nothing. Sharper source pictures would cost more failed picture searches |
| 3 | Go long form (8 minutes and more), documentary style | About 3 minutes (360 and 440 words), cut on 29 Nov because viewers stayed 41-78 seconds whatever the length | **The channel's numbers disagree with the video** | A series can now set its own length. A 6-minute dry run scored below the pass mark, so it is not switched on. See section 3 |
| 4 | Do not copy your own niche; borrow what works from other niches | DS news topics are steered toward India against China or Pakistan, which is what every large Hindi defence channel makes. The series added on 4 Dec (Bharat ke Builders, Mauka, Run It Yourself, Firmware to Edge AI) are the part nobody else makes | Partly done | Title shapes, as in rule 1 |
| 5 | Build a show, not a channel | Weekly programme with four series since 4 Dec, each with its own playlist | Done, but each episode stood alone | Each series script is now told its episode number and what the next episode is about, and the recap hands the viewer on to it. The number is saved in the history |
| 6 | Go global with automatic dubbing | DS: English subtitles, title and description automatically; an English audio track that a person must attach by hand. Edge: nothing | Not used | Nothing in code: this is a switch in YouTube Studio (section 4) |
| 7 | Use AI for quality, not quantity | Cut on 4 Dec from 7 long videos a week to 4 (DS) and 3 (Edge), with a value check before publishing | Done | Nothing. Note that on 5 Dec two Edge videos went out and DS published on a day the programme marks as off; runs started by hand bypass the programme |
| 8 | Stop spending effort on tags and SEO | About 30 tags on every upload, many near-duplicates; five standing tags on every Edge upload that were no longer true ("robotics news" on a TinyML lesson); eight generic tags ("shorts", "tech news", "future technology") pushed onto every Edge Short | **Looked automated** | At most 12 tags per upload, the most specific first. Standing tags cut to ones that are true for every video. Generic Shorts tags and generic hashtags removed. The script is asked for 10-12 tags, not 28-32 |

## 3. Length: tried in a dry run, not switched on

The video says to make videos of 8 minutes and more. This channel tried longer videos first: 4 to 5 minutes, and
viewers left after 41 to 78 seconds whatever the length. A longer video does not hold a viewer who leaves in the
first minute; it only lowers the share watched. Mid-roll adverts, the video's main argument for 8 minutes, need a
monetised channel, which needs 1,000 subscribers first. So the news videos stay at about 3 minutes.

Where the rule could fit is the series: a company's story is hard to tell in 3 minutes. A series can now set its
own length (`target_words`, `segments`, `segment_words` under its entry in `formats`). It was tried once, as a
dry run, on 6 Dec 2026:

| | |
|---|---|
| Episode | Bharat ke Builders, Skyroot Aerospace, at 700 words |
| Result | 713 words, 12 segments, 6 minutes 42 seconds. Fact-check: nothing removed |
| Value check | 3.0, then 3.2 after the edit pass, out of 5 (density 2, engagement 2 then 3). The pass mark is 3.5 |
| What the reviewer said | A longer list of facts, with figures hedged between sources, and the roles and internships the title promises only in the last segments |
| Decision | Not switched on. The three lines are left as a comment under `formats.builders` in `config.yaml` |

A longer script from the same instructions is a longer list, not a better story. To try again, change what the
series asks for first (lead with the opportunity, then use the company's story to explain it), run a dry run with
the three lines switched on, and keep them only if the value check reaches 3.5.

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
| Latest titles shown to the packaging step, on news days only | `autotube/research.py` (`title_history`), `run.py` |
| A series can set its own length (switched off) | `config.yaml` (comment under `formats.builders`), `autotube/programme.py` (`length`, `writer_block`), `autotube/research.py` (`write_script`) |
| Checks, no API calls | `tests/test_programme.py` (`test_upload_tags`, `test_episode`, `test_length`, `test_title_history`) |

To undo the tag cap, remove `max_tags` from the settings file. The other changes only alter what the model is
told; they cannot stop a video.

## 7. What the dry runs showed (6 Dec 2026)

Two dry runs on this branch, nothing uploaded.

| | Edge Cognition, Run It Yourself (Ollama on a laptop) | DS Cognition Hub, Bharat ke Builders (Skyroot) |
|---|---|---|
| Next-episode hand-off | "Next in Run It Yourself: Raspberry Pi 5 as a local AI box." | "The next episode of Bharat ke Builders is about Agnikul Cosmos." |
| Title | "Ollama on 8 GB vs 16 GB RAM: Phi-4-mini or Qwen3 8B?" | Shown the latest titles and told to vary the shape, it chose "Skyroot Vikram-1 internships list Rs 25,000-60,000 a month" over "Skyroot Reached Orbit. Where Do Indian Engineers Fit In?". The latest titles are therefore shown on news days only |
| Value check | 3.4 on both drafts | 3.0, then 3.2 (the 700-word test) |

Not caused by this branch, and still open: scripts name little-known websites aloud as sources ("per jacar.es",
"one explainer site, akkaias", "Viestories says"), and the Edge guide told 8 GB viewers to start with one model
and then install another. Both lower trust more than any tag does.

## 8. Second video: what marks a channel as mass-produced (6 Dec 2026)

- Video: "New YouTube's Algorithm ENDS Faceless AI YouTube Channels", Tim Danilov Biz, December 2026, 25:45,
  https://www.youtube.com/watch?v=aZWjjdFuH-U
- Read from its transcript on 6 Dec 2026.

**How far to trust it.** Its maker sells a tool and a paid workshop, and the video pitches both. Its account of
how YouTube reviews channels (a score from an AI model, then a contractor pressing a button) is his own
reconstruction; he says so himself ("I might be wrong here"). What it describes well, from channels he tracked
losing monetisation, is what a mass-produced channel looks like from outside. Neither channel here is monetised,
so the risk today is not losing income. It is that the same marks make viewers leave, and they will count
against the channels when they do apply.

### The marks, against both channels

| # | The mark | Both channels before 6 Dec | What changed |
|---|---|---|---|
| 1 | The same thumbnail layout every time | Edge Cognition: every thumbnail had its words in the same top-left corner. DS Cognition Hub: the face moved, the words stayed at the top | The words now sit at the top or the bottom, and on a thumbnail without a face also left, right or centred (`render.thumbnail`, `style`) |
| 2 | The same title formula | Fixed earlier the same day for news titles (`research.title_history`) | Nothing more |
| 3 | The same script framework, opening and ending | One skeleton for every video: fact-first opening, three parts, three takeaways, and a closing sentence that was word for word the same in every video | The closing line is one of five per channel (`channel.call_to_actions`); the recap has three shapes (`programme.RECAPS`). The three-part body and the fact-first opening stay: they are the format, and the channel's own retention numbers are why the opening is what it is |
| 4 | Scripts with no opinion | Sourced facts only, by rule | Each script now states the channel's read of the evidence once ("Our read:") and the strongest point against it (`research.VIEW`). It may not add a fact, a number, a prediction, or praise or blame of a person, party, government or country, and the fact-check drops it if it does. The owner can give his own view for a run started by hand (workflow input `take`) |
| 5 | Nobody reads the script before it is published | A fact-check and a value check ran, but the value check never stopped a video; scripts scoring 2.2 to 2.6 out of 5 would have gone out | `video.publish_floor` (3.0): a scheduled run does not publish a script scored below it. The day has no video and the log says why |
| 6 | Too many uploads | 4 long videos a week (DS) and 3 (Edge), cut from 7 on 4 Dec. The video calls 1 to 3 a week safe | Not changed. The floor will hold back the weakest videos |
| 7 | Every video the same length | 360 words (DS) and 440 (Edge) every time: videos the same length to within seconds | Length is chosen per video inside `video.target_words_range` (320-440 and 400-520 words) |
| 8 | No brand and no real person | A presenter cut-out on DS thumbnails; no person anywhere on Edge | Not in code. The owner made a HeyGen avatar of himself on 6 Dec; it waits for his identity check. The video's own answer to this mark is a 15-second clip of a person at the start of each video |
| 9 | A stock AI voice | Microsoft's stock voices on both channels | Not in code. The avatar came with a clone of the owner's voice |

**Not taken from the video.**

- It suggests collecting opinions from Reddit and fan sites and presenting them as the script's own. The scripts
  here state a read that follows from cited evidence, or the owner's own words. They do not borrow strangers'
  opinions and pass them off as the channel's.
- It suggests cutting pauses out of an AI voice so the voice is harder to detect. Both channels declare AI use
  on every upload; nothing here is done to hide it.

### What the owner should expect

- **Some days will have no video.** That is the floor working. The run's log ends with "NOTHING PUBLISHED TODAY"
  and the reviewer's notes. To publish that day anyway, start the run by hand with `force` ticked.
- **A series subject that is held back twice is passed over**, so one hard subject cannot stop a series.
- **The view is the pipeline's, not his, unless he writes one.** For a run started by hand, the `take` box
  takes a sentence or two of his own, which the script says as "My take".
