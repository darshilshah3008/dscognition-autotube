# Presenter welcome clip and photos

Put the AI-avatar intro clips here as `.mp4` (any resolution, with audio), one per outfit:

    01_suit.mp4
    02_pink_shirt.mp4
    03_kurta.mp4

Every daily video starts with one of them. The pipeline rotates through the files by date, so with
several clips the presenter wears something different each day. With no clips the video is made
exactly as before.

Keep each clip generic (a welcome, not today's news) so it fits any topic. 10-20 seconds works best.

## Thumbnail cutouts

A `.png` here with a transparent background (same name as the clip, e.g. `01_suit.png`) is placed on the
thumbnail as the presenter. They rotate by date the same way as the clips.

Since 29 Nov 2026 the cut-outs are three portraits of the founder made with HeyGen Creative Studio (Nano Banana
2.1), from two real photos of him and with his approval: `01_blazer_serious.png`, `02_blazer_surprised.png` and
`03_blazer_doubt.png` (navy blazer, white shirt, grey studio background removed). The word after the outfit is
the expression; the thumbnail code picks the one that fits the title's emotion (serious for alarm and rivalry,
doubt for doubt, surprised for curiosity). He did not like the earlier real photos (suit, beach, jacket, and
frames from the 2019 videos), so they were removed. These are AI-generated images of a real person, made with his
consent; the channel declares AI use on every upload. To add more, use the same framing (head and upper chest,
transparent background, about 754 px high) and put the expression in the file name (e.g. `04_blazer_point.png`).

## Welcome clip (29 Nov 2026)

`01_welcome.mp4` is the only clip: the founder's own recorded voice (`voice_intro.wav`, trimmed and levelled)
over his photo with his name and role, a slow zoom and short fades, built with `tools/welcome_clip.py`. It plays
right after the opening hook in every full video. It replaced `01_suit.mp4`, an AI-avatar clip. To change the
line, record a new one and run the tool again.

## Welcome clip (6 Dec 2026)

`01_welcome.mp4` is now the first 4 seconds of the founder's HeyGen avatar video (his avatar and cloned
voice): "Namaskar doston, main Darshil Shah, aur yeh hai DS Cognition Hub". It was made on HeyGen's free plan, so
the HeyGen watermark is part of the picture and must stay visible. The 29 Nov clip it replaces said "India ka
sabse bada defence channel", which was not true. The video description says the welcome is an AI avatar, and
uploads carry YouTube's AI-use flag (`youtube.contains_synthetic_media`).

## Edge Cognition greeting (7 Dec 2026)

`edge_welcome.mp4` is the English one: the first 3 seconds of the founder's HeyGen video for Edge Cognition
("Hi, I'm Darshil Shah, and this is Edge Cognition"), watermark left visible. Each channel names its own clips
in `video.presenter_clips`, so the Hindi greeting never plays on the English channel or the other way round.
