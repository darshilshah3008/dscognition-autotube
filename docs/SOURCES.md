# Sources: what a script may rest on, and what it says aloud

Added 6 Dec 2026. Two dry runs that day had scripts saying "per jacar.es", "says serverman.co.uk", "one explainer
site, akkaias" and "Viestories says", with speed figures and a salary taken from sites no viewer can weigh.
Every source was real and cited, so the fact-check passed. The problem was which sources, and reading web
addresses aloud.

## 1. Grades

Every source of every fact gets one grade (`autotube/common.py`, `source_grade`):

| Grade | What it is | Where it is set |
|---|---|---|
| primary | The organisation itself, a government, agency, regulator, standards body or university | Built-in list, plus `official_domains` in the channel's settings file, plus addresses ending .gov, .gov.in, .nic.in, .mil, .edu, .ac.in, .int |
| established | A publication viewers know | `known_outlets` in the channel's settings file |
| other | Everything else | Nothing to set |

"Other" is not the same as bad. A company's own website is "other" until it is added to a list, and the script
writer is told to treat it as primary when it is plainly the site of the organisation the fact is about.

## 2. What changes in a run

| Step | Before | Now |
|---|---|---|
| Research | "Prefer primary sources" | Also told what not to take facts from: explainer and "top 10" sites, content farms, machine-written summaries, job-listing and salary sites, forums, and Wikipedia except as a pointer. A benchmark counts only when the page says who ran it, on what, and how (`research.SOURCE_RULES`) |
| Run log | Number of facts and sources | Also how many facts are primary, established and other, and the sites that facts rest on alone |
| Script | Saw each fact's web addresses | Sees each address with its grade. The cold open, the on-screen numbers and the title may only rest on primary or established sources. The writer judges each "other" source itself: a national newspaper or a long-standing trade publication is used freely; a fact that rests only on a site it cannot place is used at most twice and never for a number the video's promise depends on (`research.SOURCES`) |
| Spoken words | Any site could be named | No web address is read aloud. The organisation or a known publication is named; an unknown site is described once ("one independent benchmark") or the fact is cut |
| After the first draft | Rewritten only if the value check was weak | Also sent back to the editor once if it reads a web address aloud (`research.spoken_sites`) |

Nothing here stops a video. Every source is still listed in the description.

**When the lists are thin.** The first DS Cognition Hub dry run (BrahMos, 6 Dec 2026) graded 5 of 68 facts as
primary or established, because the list was short. Held to those five, the script said the same three facts
three times and scored 2.2 out of 5. Two things changed after it: the lists were widened, and when under half of
a day's evidence is graded, the writer is told the grades say little that day and to use its own judgment
(`research.sources_block`). The rule against reading web addresses aloud always holds.

## 3. Keeping the lists right

After a run, read the log line "facts resting only on ungraded sites".

- A publication you trust appears there: add its address to `known_outlets`.
- An organisation's own site appears there often: add it to `official_domains`.
- A site you do not trust appears there: nothing to do; the rules above already limit it.

## 4. What this does not fix

A script can still be built on thin evidence when no good source exists. The honest fix for Edge Cognition's
"Run It Yourself" is the owner's own measurement on his own hardware, which no website can replace.
