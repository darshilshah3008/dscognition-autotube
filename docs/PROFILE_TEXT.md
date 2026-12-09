# Profile text: how each channel's purpose is shown, and how to change it

Each channel says why it exists in one place in this project (its `mission`), and that purpose is written out on
six public profiles. Only the two YouTube descriptions are applied from this repository. Everything else is typed
into the site by hand. This page says where each text lives, what it says now, and how to change it safely.

Last applied: 9 Dec 2026. YouTube descriptions, keywords and the Edge banner from this repository; the Edge Cognition description, both channels' links and the Edge Facebook cover in the browser, by hand.

## 1. Where the purpose comes from

| Channel | File | Field |
|---|---|---|
| DS Cognition Hub | `config.yaml` | `channel.mission` |
| Edge Cognition | `channels/edge.yaml` | `channel.mission` |

The `mission` is the source. The daily run already holds scripts and post drafts to it. The profile texts below
are shorter wordings of the same mission, cut to each site's character limit.

## 2. Where it is published

| Place | Limit | DS Cognition Hub | Edge Cognition | Applied from this repo? |
|---|---|---|---|---|
| YouTube channel description | 1,000 | `DESCRIPTION` in `channel_setup.py` | `setup.description` in `channels/edge.yaml` | Yes, "Channel setup" workflow |
| Facebook Page bio | 255 | section 4 | section 4 | No, by hand |
| Instagram bio | 150 | section 4 | section 4 | No, by hand |
| X bio | 160 | section 4 | no account known | No, by hand |
| X pinned post | 280 | section 4 | no account known | No, by hand |

Accounts: YouTube `@dscognitionhub7968` and `@EdgeCognition`; Facebook Pages "DS_Cognition_Hub" and
"Edge Cognition"; Instagram `dscognitionhub` and `edgecognition3008`; X `@DSCognitionHub`.

## 3. How the YouTube description is applied

1. On GitHub: Actions, "Channel setup", Run workflow. Choose the channel and `task = branding`
   (description, keywords and banner only) or `task = all`.
2. `channel_setup.py` checks that the YouTube login belongs to the chosen channel and stops if it does not.
3. It then **replaces** the live description:
   - DS Cognition Hub: with `DESCRIPTION` in `channel_setup.py`.
   - Edge Cognition: with `setup.description` in `channels/edge.yaml`.

So the text in these two files must always match what is live. If someone edits the description in YouTube
Studio and not here, the next "Channel setup" run puts the old text back.

The workflow does not touch Facebook, Instagram or X.

## 4. Text that is live now and exists only on the sites

Kept here so there is one copy to edit and paste from.

**DS Cognition Hub, Facebook Page bio**

```
🇮🇳 Defence और Space, आसान हिंदी में, sources के साथ।
India का Defence और Space sector startups के लिए खुल रहा है: क्या बन रहा है, कौन बना रहा है, और आपके लिए मौका कहाँ है।
▶️ https://www.youtube.com/@dscognitionhub7968
```

**DS Cognition Hub, Instagram bio**

```
🇮🇳 Defence और Space, आसान हिंदी में
क्या बन रहा है, कौन बना रहा है, आपके लिए मौका कहाँ
Sources के साथ ▶️ पूरा video YouTube पर
```

**DS Cognition Hub, X bio**

```
India's defence and space sector is opening to startups. Simple Hindi, with sources: what is being built, who builds it, and where your opportunity is.
```

**DS Cognition Hub, X pinned post**

```
DS Cognition Hub क्यों है?

India का Defence और Space sector private companies और startups के लिए खुल रहा है। हम आसान हिंदी में, sources के साथ दिखाते हैं: क्या बन रहा है, कौन बना रहा है, और आपके लिए मौका कहाँ है।

▶️ youtube.com/@dscognitionhub7968
```

**Edge Cognition, Facebook Page bio**

```
AI that runs on the device, not the cloud. Edge AI explained at three levels: the simple version, how it works, and the engineer's view with real numbers.
What runs on a device today, and how to build it.
▶️ https://www.youtube.com/@EdgeCognition
```

**Edge Cognition, Instagram bio**

```
AI that runs on the device, not the cloud
One subject, 3 levels: simple • how it works • engineer's view
▶️ Full videos on YouTube @EdgeCognition
```

## 5. Changing the purpose text

1. Change `channel.mission` in the channel's config file first, if the purpose itself is changing.
2. YouTube: edit `DESCRIPTION` (DS) or `setup.description` (Edge), keep it under 1,000 characters, merge, then
   run "Channel setup" with `task = branding`.
3. Facebook, Instagram, X: edit the text in section 4, keep it under the limit in section 2, and paste it into
   each profile's edit screen.
4. Update the "Last applied" date at the top of this page.

## 6. Things to know

- Both YouTube channels are under one Google login. Studio acts as whichever channel is selected, so check the
  channel name in the left panel before saving.
- Facebook has one bio field per Page. There is no separate long "About" text.
- Instagram links can only be changed in the mobile app; the bio can be changed on the web.
- Not affected by any of this: the `description_footer` added under every video (same config files), and the
  channel keywords.
- 9 Dec 2026: on Edge Cognition the "Channel setup" run reported OK but the description did not change (its keywords
  and banner did). The description was pasted into Studio by hand from `setup.description`. Cause not found; until
  it is, check the live text after a run and paste it by hand if it is unchanged.
- 9 Dec 2026: each channel's YouTube links now include the other channel ("Edge Cognition (English)" on DS,
  "DS Cognition Hub (Hindi)" on Edge, which replaced an X search link). Links are set in Studio, not from this repo.
- The Edge Cognition Facebook cover is `assets/channel/edge/channel_banner.jpg`, uploaded by hand.
