"""Topic selection, cited research, script writing, fact-check and translation (Claude API)."""
from __future__ import annotations

import json
import re

import anthropic

from . import programme, visuals
from .common import domain, is_official, log, parse_json, prompt, source_grade

_client = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=4, timeout=600)
    return _client


USAGE: list[dict] = []      # one row per model reply in this run, for the cost record (cost() below)


def _note(model: str, resp) -> None:
    """Remember what one reply used. Never raises: the cost record must not be able to stop a video."""
    try:
        u = resp.usage
        st = getattr(u, "server_tool_use", None)
        USAGE.append({"model": model, "in": u.input_tokens or 0, "out": u.output_tokens or 0,
                      "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
                      "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                      "searches": (getattr(st, "web_search_requests", 0) or 0) if st else 0})
    except Exception as e:  # noqa: BLE001
        log.warning("usage not recorded: %s", e)


def cost(cfg: dict) -> dict:
    """What this run's model calls cost so far, from models.prices (USD per million tokens [input, output]).
    A model with no price is counted in `unpriced_calls` and left out of `usd`, so the total is never a guess."""
    m = cfg.get("models") or {}
    prices, per_search = m.get("prices") or {}, float(m.get("web_search_per_1000") or 0) / 1000
    by, unpriced = {}, 0
    for u in USAGE:
        row = by.setdefault(u["model"], {"calls": 0, "in": 0, "out": 0, "searches": 0, "usd": 0.0})
        row["calls"] += 1
        row["in"] += u["in"] + u["cache_write"] + u["cache_read"]
        row["out"] += u["out"]
        row["searches"] += u["searches"]
        row["usd"] += u["searches"] * per_search
        p = prices.get(u["model"])
        if not p:
            unpriced += 1
            continue
        row["usd"] += ((u["in"] + 1.25 * u["cache_write"] + 0.05 * u["cache_read"]) * float(p[0])
                       + u["out"] * float(p[1])) / 1e6
    for row in by.values():
        row["usd"] = round(row["usd"], 4)
    return {"usd": round(sum(r["usd"] for r in by.values()), 4), "calls": len(USAGE),
            "searches": sum(r["searches"] for r in by.values()), "unpriced_calls": unpriced, "by_model": by}


def _text(resp) -> str:
    return "".join(b.text for b in resp.content if b.type == "text")


def ask(model: str, system: str, user, max_tokens: int = 8000) -> str:
    content = user if isinstance(user, list) else [{"type": "text", "text": user}]
    r = client().messages.create(model=model, max_tokens=max_tokens, system=system,
                                 messages=[{"role": "user", "content": content}])
    _note(model, r)
    return _text(r)


SUBMIT = {"name": "submit", "description": "Submit the finished result as one JSON object.",
          "input_schema": {"type": "object", "additionalProperties": True}}


def ask_json(model: str, system: str, user, max_tokens: int = 8000, tries: int = 4, need: tuple = (), check=None):
    """Ask for a JSON object. The model is asked to return it through the submit tool, whose input is always
    well-formed JSON (plain-text JSON broke on unescaped quotes); a plain-text JSON reply is still accepted.
    A reply cut off by the token limit, which also covers any thinking the model does first, is retried
    with more room. Streaming is used so long replies do not hit the non-streaming time limit."""
    content = user if isinstance(user, list) else [{"type": "text", "text": user}]
    last = None
    for _ in range(tries):
        try:
            with client().messages.stream(
                    model=model, max_tokens=max_tokens, tools=[SUBMIT], tool_choice={"type": "auto"},
                    system=system + "\nReturn the result by calling the submit tool exactly once, with the JSON "
                                    "object described as the tool input (its keys at the top level). "
                                    "Do not write the JSON as text.",
                    messages=[{"role": "user", "content": content}]) as st:
                r = st.get_final_message()
            _note(model, r)
            if r.stop_reason == "max_tokens":
                last = f"reply cut off at {max_tokens} tokens"
                log.warning("JSON reply cut off at %d tokens, retrying with more", max_tokens)
                max_tokens = min(int(max_tokens * 1.7), 60000)
                continue
            out = next((blk.input for blk in r.content
                        if blk.type == "tool_use" and isinstance(blk.input, dict) and blk.input), None)
            if out is None:
                out = parse_json(_text(r))
            # the object sometimes arrives wrapped in one extra key ({"result": {...}}): unwrap it
            if need and isinstance(out, dict) and not all(k in out for k in need):
                inner = [v for v in out.values() if isinstance(v, dict) and all(k in v for k in need)]
                if not inner:
                    raise ValueError(f"reply lacks {need}; got keys {list(out)[:8]}")
                out = inner[0]
            # a nested list or object sometimes arrives as a JSON-encoded string ("segments": "[{...}]"): decode it
            if isinstance(out, dict):
                for k, v in list(out.items()):
                    if isinstance(v, str) and v.lstrip()[:1] in ("[", "{"):
                        try:
                            out[k] = json.loads(v)
                        except json.JSONDecodeError:
                            pass
            if check:
                check(out)      # raises ValueError when the shape is wrong, so the reply is asked for again
            return out
        except (ValueError, json.JSONDecodeError) as e:
            last = e
            log.warning("JSON parse failed, retrying: %s", e)
    raise RuntimeError(f"model did not return JSON: {last}")


# ------------------------------------------------------------------ 1. pick
def pick_topic(cfg, candidates: list[dict], recent_topics: list[str], category: str | None = None,
               performance: list[str] | None = None):
    if not candidates:
        return None
    listing = "\n".join(f"[{i}] ({c['feed']}, {c['tier']}) {c['title']} — {c['summary'][:250]}"
                        for i, c in enumerate(candidates[:30]))
    sys = ("You are the editor of a YouTube channel. Channel niche: " + cfg["channel"]["niche"])
    reach = (cfg["channel"].get("reach_signals") or "").strip()
    reach = (" WHAT THIS AUDIENCE WATCHES (from the channel's own numbers; use it to choose between suitable "
             "stories, never to pick a weak or off-topic one): " + " ".join(reach.split()) + " ") if reach else " "
    brief = prompt(cfg, "pick_brief", "")
    if brief:   # channel profile: its own audience and order of preference
        user = (f"Candidate news items from the last 48 hours:\n{listing}\n\n"
                f"Topics already covered recently (do not repeat):\n- " + "\n- ".join(recent_topics[-40:] or ["(none)"]) +
                "\n\n" + brief.strip() + reach
                + (f"TODAY IS A {category.upper()} DAY: pick only a {category} story; return index null if no "
                   f"{category} item has enough substance. " if category else "")
                + ("HOW PAST VIDEOS DID (views so far; a weak signal while there are few videos): "
                   + "; ".join(performance) + ". Between otherwise similar stories, prefer the kind of subject "
                   "that got more views per day. " if performance else "") +
                'Return {"index": <int or null if nothing is suitable>, "topic": "<one-line topic>", '
                '"angle": "<what the explainer should cover>"}')
        return ask_json(cfg["models"]["picker"], sys, user, 3000)
    user = (f"Candidate news items from the last 48 hours:\n{listing}\n\n"
            f"Topics already covered recently (do not repeat):\n- " + "\n- ".join(recent_topics[-40:] or ["(none)"]) +
            "\n\nPick the ONE item that would make the most valuable 4-5 minute fact-based explainer for this audience: "
            "Hindi-speaking Indian viewers who follow India's defence and space programmes. "
            + (f"TODAY IS A {category.upper()} DAY (the channel alternates defence and space): pick only a "
               f"{category} story; return index null if no {category} item has enough substance. "
               if category else "")
            + ("HOW PAST VIDEOS DID (views so far; a weak signal while there are few videos): "
               + "; ".join(performance) + ". Between otherwise similar stories, prefer the kind of subject "
               "that got more views per day. " if performance else "") +
            "ORDER OF PREFERENCE: (1) an Indian story: a concrete development in an Indian system, service, mission "
            "or deal (ISRO, DRDO, HAL, Army, Navy, Air Force, Indian defence industry or private space firms, "
            "tests, launches, inductions, contracts, budgets, official reports); (2) a foreign story that directly "
            "involves or affects India (neighbours' capabilities, deals India is part of, technology India is "
            "pursuing); (3) only if nothing in 1 or 2 has enough substance, the single biggest world defence or "
            "space development, chosen for how strong the India comparison is. "
            "Within a level prefer what many Indians would search for today, official announcements, and concrete "
            "technical substance." + reach +
            "Avoid: opinion pieces, rumours, items with too little substance, sponsored content. "
            'Return {"index": <int or null if nothing is suitable>, "topic": "<one-line topic>", '
            '"angle": "<what the explainer should cover, incl. India/global comparison if relevant>"}')
    return ask_json(cfg["models"]["picker"], sys, user, 3000)


# ------------------------------------------------------------------ 2. research
RESEARCH_SYS = """You are a meticulous defence & space research analyst preparing a fact base for an explainer video.
Rules:
- Use the provided source documents and web search. Prefer primary/official sources (government, space agencies,
  ministries, company filings/press releases) and established outlets. Search to corroborate key facts with a
  second independent source, and to add accurate background (specifications, history, comparisons).
- Write the result as a list of short atomic facts, ONE fact per line, each starting with "FACT: ".
- Every fact MUST be grounded in a citation. Do not state anything you cannot cite.
- Keep exact numbers, units, dates and names as the sources give them. Note when sources disagree.
- Do not include speculation, rumours, or unnamed-source claims unless clearly labelled as such by the source.
- Aim for 40-70 facts in five groups:
  1. THE NEWS: what happened, key specifications/numbers, who is involved, what comes next (as officially stated).
  2. INDIA TODAY: India's own programmes, capabilities, budgets, timelines and status in the SAME area
     (search ISRO, DRDO, MoD, PIB, HAL/BEL and reputable Indian outlets).
  3. THE GAP: concrete, sourced comparisons between India and the global leaders in this area.
  4. HOW INDIA CAN IMPROVE: recommendations made by official bodies (CAG reports, Parliamentary Standing
     Committee on Defence / on Science & Technology, MoD, ISRO, NITI Aayog) and recognised experts or think
     tanks (MP-IDSA, ORF, Takshashila, Carnegie India, CSIS, RAND, SIPRI, IISS). Each recommendation fact must
     name who made it.
  5. THE OPPORTUNITY (search for it: this group is the reason the channel exists). The Indian private
     companies, startups and public-sector units that build, supply or could build this: who they are, what
     they make, their contracts, funding and tests. The schemes that open the door: iDEX challenges, IN-SPACe
     authorisations, indigenisation lists, defence corridors, the Technology Development Fund, ISRO technology
     transfer. And the skills, roles, internships or openings these organisations have themselves published.
     Only what a source states: never invent an opening, a salary or a requirement.
- Prefix each fact with its group, e.g. "FACT: [INDIA TODAY] ..."."""


def research(cfg, topic: str, angle: str, docs: list[dict]) -> list[dict]:
    """docs: [{title, url, text}]. Returns evidence items with verbatim cited quotes."""
    content = []
    for d in docs:
        content.append({"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": d["text"][:60000]},
                        "title": d["title"][:250], "context": d["url"], "citations": {"enabled": True}})
    content.append({"type": "text", "text": f"Topic: {topic}\nAngle: {angle}\n\nBuild the cited fact base now."})
    messages = [{"role": "user", "content": content}]
    tools = [{"type": cfg["models"]["web_search_tool"], "name": "web_search", "max_uses": cfg["models"]["max_web_searches"]}]
    blocks = []
    for _ in range(4):  # server tools may pause long turns
        r = client().messages.create(model=cfg["models"]["research"], max_tokens=16000,
                                     system=prompt(cfg, "research_sys", RESEARCH_SYS).rstrip() + SOURCE_RULES,
                                     messages=messages, tools=tools)
        _note(cfg["models"]["research"], r)
        blocks.extend(r.content)
        if r.stop_reason != "pause_turn":
            break
        messages = messages + [{"role": "assistant", "content": r.content}]

    evidence = []
    for b in blocks:
        if b.type != "text" or not getattr(b, "citations", None):
            continue
        claim = re.sub(r"^\s*(FACT:)?\s*(\[[A-Z ]+\])?\s*", "", b.text.strip())
        if len(claim) < 12:
            continue
        quotes, urls, titles = [], [], []
        for c in b.citations:
            if c.type == "web_search_result_location":
                url, title = c.url, c.title or ""
            else:  # document citation
                di = getattr(c, "document_index", 0) or 0
                url, title = (docs[di]["url"], docs[di]["title"]) if di < len(docs) else ("", "")
            quotes.append(c.cited_text.strip())
            urls.append(url)
            titles.append(title)
        evidence.append({"id": f"E{len(evidence) + 1}", "claim": claim, "quotes": quotes, "urls": urls, "titles": titles})
    log.info("research produced %d cited facts from %d sources", len(evidence),
             len({u for e in evidence for u in e["urls"]}))
    grades = [evidence_grade(e) for e in evidence]
    log.info("source grades: %s", ", ".join(f"{grades.count(g)} {g}" for g in _GRADES))
    weak = sorted({domain(u) for e in evidence if evidence_grade(e) == "other" for u in e["urls"] if u})
    if weak:
        log.info("facts resting only on ungraded sites: %s", ", ".join(weak)[:600])
    return evidence


def evidence_ok(evidence: list[dict]) -> tuple[bool, str]:
    urls = {u for e in evidence for u in e["urls"] if u}
    domains = {domain(u) for u in urls}
    if len(evidence) < 15:
        return False, f"only {len(evidence)} cited facts"
    if not any(is_official(u) for u in urls) and len(domains) < 3:
        return False, f"weak sourcing: {len(domains)} domains, no official source"
    return True, f"{len(evidence)} facts, {len(domains)} domains"


_GRADES = ("primary", "established", "other")


def evidence_grade(e: dict) -> str:
    """The best grade among an evidence item's sources (common.source_grade)."""
    grades = {source_grade(u) for u in e.get("urls") or [] if u}
    return next((g for g in _GRADES if g in grades), "other")


def _ev_block(evidence: list[dict]) -> str:
    """The evidence as the writer sees it. Each source carries its grade, so the writer knows which facts can
    carry a headline and which come from a site no viewer has heard of (SOURCES below)."""
    lines = []
    for e in evidence:
        srcs = "; ".join(sorted({f"{domain(u)} [{source_grade(u)}]" for u in e["urls"] if u}))
        q = " | ".join(f'"{q[:300]}"' for q in e["quotes"][:3])
        lines.append(f"{e['id']}: {e['claim']}\n    quotes: {q}\n    sources: {srcs}")
    return "\n".join(lines)


# Added to every research request, whichever channel's research instructions are in use (6 Dec 2026). The dry
# runs took speed figures from promptquorum.com and jacar.es and a salary from a job-listing site.
SOURCE_RULES = """
- SOURCE QUALITY. Take facts from: the organisation the fact is about (its own website, documentation, code
  repository, filings, press releases); governments, regulators, standards bodies and universities; and established
  publications with named reporters or editors. Do NOT record a fact from: search-optimised explainer or "top 10"
  sites, content farms, machine-written summaries, job-listing or salary aggregators, forum posts, or any site you
  cannot identify as one of the kinds above. Use Wikipedia only to find the primary source, then cite that source.
  If a figure can only be found on such a site, leave it out and, if it matters, record that no reliable source
  gives it. A benchmark counts only when the page says who ran it, on what hardware, and how."""


# What the viewer hears about sources (6 Dec 2026). Scripts said "per jacar.es", "says serverman.co.uk", "one
# explainer site, akkaias" and "Viestories says": web addresses read aloud, and headline numbers resting on sites
# no viewer can weigh. Every source is still listed in the description; this is about what is spoken and what a
# headline may rest on.
SOURCES = """SOURCES (what a headline may rest on, and what is said aloud):
- Every evidence item lists its sources with a grade. [primary] = the organisation itself, a government, agency,
  regulator, standards body or university. [established] = a publication viewers know. [other] = not on the
  channel's list: treat it as primary only when it is plainly the website, documentation or repository of the
  organisation the fact is about; otherwise it is a site the viewer has never heard of.
- The first sentence of the cold open, every key_stat and every number in the title must come from an item with
  a primary or established source (or the organisation's own site).
- The channel's list is short, so judge each [other] source yourself. A national newspaper, a wire service, a
  long-standing trade or defence publication, a think tank or the subject's own site is a good source even when it
  is marked [other]: use it freely. A site you cannot place (a search-optimised explainer, a content farm, an
  aggregator, a job-listing site, a blog with no named author) is a weak source: use a fact that rests only on
  weak sources at most twice in the whole script, only for a detail no better item gives, and never for a number
  the video's promise depends on.
- Never thin the script to obey these rules. If good sources cannot fill a part, say less in that part and more
  where the evidence is strong; do not repeat a well-sourced fact to fill the space.
- Never say a web address or a site's domain aloud ("jacar.es", "llamaperf.com", "serverman.co.uk"). Name a
  source aloud only when it is the organisation itself ("ISRO says", "Ollama's documentation says") or a
  publication viewers know ("Reuters reports", "IEEE Spectrum"). For an unknown site, say once what kind of source
  it is ("one independent benchmark", "a job-listing site") or leave the fact out. Never say "Wikipedia says".
- Do not walk the viewer through disagreements between sources unless the disagreement is the story: pick the
  figure from the best source and attribute it once.

"""


def sources_block(evidence: list[dict]) -> str:
    """The SOURCES rules for today's evidence. When the channel's lists grade under half of the evidence as primary
    or established (dry run 6 Dec 2026: a BrahMos script had 5 graded facts of 68, was held to them, and came out
    as the same three facts said three times), the writer is told the grades are thin today."""
    graded = sum(1 for e in evidence if evidence_grade(e) != "other")
    if evidence and graded * 2 < len(evidence):
        return SOURCES.rstrip("\n") + (
            f"\n- TODAY the channel's list covers only {graded} of {len(evidence)} evidence items, so the grades "
            "say little: rely on your own judgment of each source as described above, and use the whole evidence "
            "list. The rule about web addresses spoken aloud still holds.\n\n")
    return SOURCES


_SPOKEN_SITE = re.compile(r"\b[a-z0-9][a-z0-9-]{1,40}\.(?:com|org|net|io|ai|in|es|tech|dev|co\.uk|co\.in|co|info|"
                          r"xyz|me|app|blog)\b", re.I)
# publications that are known by their web address
_SAID_ALOUD = {"space.com"}


def spoken_sites(script: dict) -> list[str]:
    """Web addresses that would be read aloud ("per jacar.es"), in the order they appear. A publication known
    by its address (Space.com) is left alone; product names such as llama.cpp do not match."""
    found = []
    for seg in script.get("segments") or []:
        for m in _SPOKEN_SITE.finditer(str(seg.get("narration") or "")):
            site = m.group(0).lower()
            if site not in _SAID_ALOUD and site not in found:
                found.append(site)
    return found


# ------------------------------------------------------------------ 3. write
WRITER_SYS = """You write scripts for "{name}", a YouTube channel. {niche}
Style: clear, engaging, confident narrator; short spoken sentences; explain jargon in one line; no hype words
("shocking", "insane"); no clickbait that the facts don't support. Spoken for an Indian audience.

ABSOLUTE FACT RULES
- Every specific claim (number, date, name, specification, event, quote, ranking) MUST come from the evidence list,
  and the segment must list the evidence IDs it uses.
- You may add connective/explanatory sentences only if they contain no new specific facts.
- Never invent numbers, comparisons, or predictions. If evidence is missing for something, leave it out.
- Attribute disputed or estimated figures ("according to the Ministry of Defence", "SpaceNews reports").
"""


# What makes a script worth watching, not only correct (5 Dec 2026). The dry-run scripts were accurate and useful
# but read as organised lists of facts: no person, no example carried through, questions raised and never answered.
ENGAGE = """WHAT MAKES PEOPLE STAY (applies to every video; the reviewer scores it):
- Carry the video on ONE real person, team or concrete case from the evidence (a founder, an engineer, a
  candidate facing the rule, one board on one desk, one test on one day) and come back to it in each part, so
  the facts happen to someone. Never invent a person, a quote or a detail: use only what the evidence gives. If
  the evidence has no such case, use one concrete worked example with the real numbers ("say you scored...").
- Any question the script asks the viewer, above all the one in the cold open, gets a direct, plain answer
  later, in words that echo the question.
- Explain every term, acronym and unit in a few words the first time it is spoken, or leave it out.
- One surprise per part: a number or fact that goes against what a newcomer would expect, set up before it lands.
- Prefer three facts that connect to seven that are listed. Cut reference codes, lists of places and any detail
  the viewer cannot use.

"""


# Where the view is said (15 Dec 2026). It was one line in the last segment before the recap, and the owner still
# felt the videos had no opinion: the recap that followed went back to facts, so the view was not what the viewer
# was left with. It is now the close of the video: in the recap, after the takeaways, right before the call to action.
VIEW_PLACE = ("in the RECAP (the last segment), after its takeaways and the step to watch and right before the call "
              "to action, so it is the last thing the viewer hears before the closing line. It is extra to the "
              "recap's word limit: up to 50 more words for the view and the point against it together. Do not "
              "state it anywhere earlier in the script")


# The channel has a point of view (6 Dec 2026). The scripts were accurate lists of sourced facts with nothing a
# viewer could agree or disagree with, which is what a machine-made script sounds like. The view is a judgment
# about facts already spoken, never a new fact, and the fact-check keeps it only on that condition.
VIEW = """THE CHANNEL HAS A VIEW (a script that only lists facts gives the viewer nothing to agree or disagree with):
- Once, {place}, say in one or two sentences what the evidence adds up to, in the
  channel's own voice, beginning with the words "Our read:". It is a judgment a careful person could defend from
  facts already spoken in this script: what the real bottleneck is, what matters more than it seems, what is
  over-rated or under-rated, what a newcomer should do first. It is NOT a new fact, a prediction, a number, or
  praise or blame of a person, a party, a government or a country.
- Follow it with one sentence giving the strongest point against that read, taken from the evidence where the
  evidence has one.
- The comment_question asks viewers whether they agree with that read, in plain words.

"""


# The view in the owner's name (10 Dec 2026). The owner cannot know each day's subject in advance, so he asked for
# the view to be written for him and said as his own. Same limits as "Our read:": a judgment about facts already
# spoken, with the strongest point against it. Switched on by video.owner_voice; channel.owner_profile says who
# he is, so the judgment comes from his standpoint and not from nowhere.
OWNER_VIEW = """THE OWNER'S VIEW, WRITTEN FOR HIM (a script that only lists facts gives the viewer nothing to agree or disagree with):
The channel's owner presents these videos. He is {profile}
- Once, {place}, give his view in two or three short sentences, beginning with the
  words "My take:". First the judgment, plainly, in the first person. Then the ONE fact already spoken in this
  script that it rests on, joined with "because" or "so". Where it honestly applies, say what his own field makes
  him notice (what is hard to build, test, certify or keep running; what a newcomer should learn first). Never
  claim an experience, a job, an employer or a credential for him.
- It is a judgment a careful engineer could defend from facts already spoken in this script: what the real
  bottleneck is, what matters more than it seems, what is over-rated or under-rated, what a newcomer should do
  first. It is NOT a new fact, a prediction, a number, or praise or blame of a person, a party, a government or a
  country. Measured, specific and calm: no "I think maybe", no slogans, no outrage.
- Follow it with one sentence giving the strongest point against that view, taken from the evidence where the
  evidence has one.
- The comment_question asks viewers whether they agree with his take, in plain words.

"""
OWNER_DEFAULT = "an embedded-software engineer who explains this field to students and working engineers."


def view_block(cfg) -> str:
    """The VIEW rules; or the owner's own take when he has written one for this video (workflow input `take`);
    or, with video.owner_voice on, a view written for him and said as "My take:"."""
    take = " ".join(str((cfg.get("video") or {}).get("owner_take") or "").split())
    if not take:
        if (cfg.get("video") or {}).get("owner_voice"):
            profile = " ".join(str((cfg.get("channel") or {}).get("owner_profile") or OWNER_DEFAULT).split())
            return OWNER_VIEW.replace("{profile}", profile).replace("{place}", VIEW_PLACE)
        return VIEW.replace("{place}", VIEW_PLACE)
    return ("THE OWNER'S OWN TAKE. The channel's owner, an embedded-software engineer, wrote this about today's "
            "subject. Say it " + VIEW_PLACE + ", as his view, beginning \"My take:\", in his "
            "words, tightened for speech. Keep his meaning; add nothing to it. If it states a fact that is not in "
            "the evidence, leave that fact out and keep the opinion. Then one sentence giving the strongest point "
            "against it, from the evidence where the evidence has one. The comment_question asks viewers whether "
            f"they agree with him.\nHIS TAKE: {take[:900]}\n\n")


def write_script(cfg, topic: str, angle: str, evidence: list[dict], lessons: str = "",
                 fmt: dict | None = None) -> dict:
    sys = prompt(cfg, "writer_sys", WRITER_SYS).format(name=cfg["channel"]["name"], niche=cfg["channel"]["niche"])
    words, segs, seg_words = programme.length(cfg, fmt)
    # the channel's videos are short on purpose; a series that sets its own target_words is the longer test
    pace = ("This episode is longer than the channel's news videos on purpose (see the series block below): length "
            "must come from new facts and the story's steps, never from repeating or padding."
            if (fmt or {}).get("target_words") else
            "Viewers of the earlier, longer videos left after 22-105 seconds: this one is short on purpose. Cut "
            "anything a\nviewer would not miss.")
    lessons_block = ("LESSONS FROM THIS CHANNEL'S OWN RESULTS (yesterday's analysis; follow them where they fit this "
                     "topic, but never at the cost of accuracy, sourcing or the format above):\n" + lessons + "\n\n"
                     ) if lessons else ""
    # a series episode (autotube/programme.py) keeps the three-part shape but answers its own three questions
    lessons_block = (programme.writer_block(fmt or {}) + programme.style_block(fmt or {}) + ENGAGE
                     + view_block(cfg) + sources_block(evidence) + lessons_block)
    user = f"""Topic: {topic}
Angle: {angle}

EVIDENCE (the only facts you may use):
{_ev_block(evidence)}

Write a ~{words}-word narration in {segs} segments (each {seg_words} words) using the channel's FIXED FORMAT below.
{pace}
The same format every day is deliberate: viewers learn it, and it lets them follow a hard topic step by step.
Write the script in English; it is translated into Hindi afterwards. The Hindi phrases below only show the
intended tone and wording of the final video.

THE FORMAT: "3 सवाल" (3 questions). The whole video answers three questions, in this order:
  Q1 क्या हुआ, और यह कैसे काम करता है?   (the news and the technology)
  Q2 भारत आज कहाँ खड़ा है?                (India's programmes, status and the honest gap)
  Q3 आगे क्या, और आपके लिए मौका कहाँ है?    (the attributed next step, then the opportunity for the viewer)

SEGMENT PLAN (set "part" on every segment exactly as shown)
1. COLD OPEN, part 0, max 40 words (about 15 seconds; at 55 words it ran 26-31 seconds and 30-40% of viewers
   had left by second 10). The first sentence IS the payoff the title and thumbnail promise: the single
   most striking, verifiable fact, with its number or the name viewers know, in 12 words or fewer, so it is
   fully spoken within the first 3-4 seconds (it is also the first line of the Short, where viewers decide in about
   3 seconds whether to scroll on). Retention data shows most viewers leave in the first half minute; nothing may
   delay this fact. Second sentence: the SHORT ANSWER to the title's question, stated plainly (yes, no, not
   yet, by which date, who, how much), so a viewer who leaves after 30 seconds already has it; the rest of the
   video is the proof and the detail. Third: one open loop that doubles as why it matters to India: a specific
   surprising thing the viewer will learn near the end (it must be answered in Q3 or the recap). Do NOT list the
   three questions here: a table of contents delays the story; the on-screen chips already show the format.
   No greeting, no channel name, no "in this video", no background.
2-3. Q1, part 1 (2 segments). Result first, explanation second: say what happened before how it works.
   One mechanism or one number per segment. Use one everyday comparison to make the hardest number click.
4-5. Q2, part 2 (2 segments). What India has today, then the gap as a fair, sourced, like-for-like comparison
   (same unit, same year where the evidence allows). Neither boastful nor dismissive.
6-7. Q3, part 3 (2 segments where the evidence allows). First, briefly, the next step: ONE recommendation from
   the evidence, always attributed ("The Parliamentary Standing Committee on Defence recommended...", "Analysts
   at MP-IDSA argue..."). Then THE OPPORTUNITY, which is the reason this channel exists: name the Indian private
   companies, startups, public-sector units or schemes in the evidence that build or could build this, what
   they make, and which skills or roles that work needs, so that a student or engineer watching knows where
   they could fit in. Only what the evidence states: never invent an opening, a salary or a requirement. If the
   evidence holds no opportunity facts, say plainly what kind of organisation does this work in India and stop
   there. The viewer must finish this part informed and encouraged, not only worried about a gap. Close the
   open loop here.
Every segment after the cold open starts with its most concrete sentence, never with a lead-in such as "let us
understand" or "now the question is". Cut any sentence that repeats an earlier one.
Last. RECAP, part 0, max 70 words. Answer the title's question in one plain sentence. Then exactly three takeaways, one per
   question, each one sentence that stands on its own: do not number them aloud ("one", "two", "first"), because
   a takeaway removed by the fact-check would leave the count broken. Then one upcoming officially stated step to watch for. Then this call to action:
   "{cfg['channel']['call_to_action']}"

RULES THAT KEEP PEOPLE WATCHING
- Each question is a small story: SETUP (what we want to know) -> TENSION (why it is hard or surprising)
  -> PAYOFF (the answer, with the number). Never end a part without its payoff.
- RE-HOOK at every part change: the first segment of Q2 and of Q3 opens with one short line that banks what we
  just learned and one line that raises the next question ("तो SpaceX ने यह कर दिखाया. पर भारत? ...").
- Join ideas with "लेकिन / but" and "इसलिए / so", never a flat list of "and then" facts.
- Headings are the viewer's map: each "heading" is a short QUESTION or a concrete claim that the segment
  answers (e.g. "रॉकेट हवा में कैसे पकड़ा?", "ISRO का RLV कहाँ तक पहुँचा?"). No poetic or vague labels.
- Every segment must earn its place with concrete facts from the evidence; cut background the story does not need.
- Short spoken sentences. One idea per sentence. Speak to the viewer as "you".
- Involve the viewer: once in Q1 or Q2 ask what they would expect before revealing a result; once near the end
  invite a comment on one specific question about India's next step.
- Sound like an enthusiastic, well-prepared teacher: energetic, never exaggerated. No filler, no repetition.
- The voice engine takes its energy from punctuation: short sentences, real questions, and an exclamation mark
  on the few genuinely striking facts (at most one per segment).

{lessons_block}Return JSON:
{{"title": "max 60 characters; a short question or contrast that names the news AND India, e.g. 'SpaceX Caught a Starship. Where Does ISRO Stand?'; accurate, no clickbait the facts don't support",
  "category": "defence or space: whichever this video is mainly about",
  "social_post": "a Facebook post in plain ENGLISH announcing this video, 60-90 words: line 1 the hook as a question with a flag emoji; then '3 questions, answered with sources (video is in Hindi):' and the three questions numbered 1️⃣ 2️⃣ 3️⃣ in a few words each; then one question inviting comments. No link and no hashtags (they are added automatically). Only facts from the evidence",
  "social_caption": "one short ENGLISH line for the Short/Reel (max 15 words) that names the subject and asks the question, no hashtags",
  "comment_question": "one specific, easy-to-answer question for viewers about India's next step in this story; it is posted as the first comment, so it must make sense on its own",
  "thumbnail_text": "1-3 words, ENGLISH in capitals, the way big Hindi explainer channels do it. It MUST contain the name of the subject that viewers already know (TEJAS, ISRO, BRAHMOS, AGNI-5, RAFALE, CHANDRAYAAN...) plus one word of tension: e.g. 'TEJAS DELAY', 'ISRO NEXT?', 'INDIA VS CHINA', 'BRAHMOS 800 KM', 'RAFALE DEAL?'. Never only a date, a number or a generic phrase (not 'MARCH 2027', not 'BIG UPDATE'): someone who sees only these words must know what the video is about. Never a sentence, never a repeat of the title, nothing the facts do not support",
  "description_intro": "2-3 sentence factual summary for the description; the first sentence states the news",
  "tags": ["10-12 search tags, most important first, each 1-4 words, every one true to this video's content. Cover, in this order: (1) the exact subject and its variants (e.g. 'Voyager 1', 'Voyager 1 latest news', 'Voyager 1 explained'); (2) the organisations, programmes and hardware named in the script (ISRO, NASA, DRDO, the specific rocket, missile, aircraft or mission); (3) the India comparison (e.g. 'ISRO vs NASA', 'India vs China defence'); (4) the broad searches for this field (e.g. 'space news India', 'defence news India', 'ISRO news'). No duplicates, no tags about things the video does not cover"],
  "segments": [{{"part": 0,
                "heading": "on-screen heading, max 7 words, a question or concrete claim",
                "narration": "spoken text",
                "evidence": ["E1", "E4"],
                "key_stat": {{"value": "ONE number with unit that is spoken in this segment, e.g. '70 m' or 'Rs 8,240 crore' (or null if none stands out)", "label": "max 5 words saying what the number is"}},
                "image_queries": ["2-3 different Wikimedia Commons searches (2-4 words each) for REAL photos of the concrete subjects of this segment, e.g. 'PSLV launch', 'Satish Dhawan Space Centre', 'HAL Tejas'. In segment 1 the first search must be the main subject of the whole video seen from outside (the aircraft, rocket, ship or missile itself), because that photo becomes the thumbnail"]}}]}}"""
    custom = prompt(cfg, "writer_user", "")
    if custom:   # channel profile: its own format; <<TOKENS>> are filled in here (the text contains JSON braces)
        user = custom
        for token, value in (("<<TOPIC>>", topic), ("<<ANGLE>>", angle), ("<<EVIDENCE>>", _ev_block(evidence)),
                             ("<<WORDS>>", str(words)), ("<<CTA>>", cfg["channel"]["call_to_action"]),
                             ("<<LESSONS>>", lessons_block)):
            user = user.replace(token, value)
    return ask_json(cfg["models"]["writer"], sys, user, 24000, need=("title", "segments"), check=_script_shape)


def _script_shape(out: dict) -> None:
    """A script must be a list of segment objects, each with spoken narration (21 Nov: a reply whose segments came
    back as text crashed the opening check)."""
    segs = out.get("segments")
    if not isinstance(segs, list) or len(segs) < 3:
        raise ValueError(f"segments is not a list of segments ({type(segs).__name__})")
    for i, seg in enumerate(segs):
        if not isinstance(seg, dict) or not isinstance(seg.get("narration"), str) or not seg["narration"].strip():
            raise ValueError(f"segment {i} has no narration text")


# ------------------------------------------------------------------ 3b. packaging (title + thumbnail words)
PACKAGE_SYS = """You package fact-checked Hindi explainer videos about defence and space for an Indian audience.
Your only job is the title and the 1-3 thumbnail words: together they decide whether anyone clicks.
The viewer sees the thumbnail first and the title second, for about one second, on a phone.

WHAT MAKES PEOPLE CLICK (and still trust the channel afterwards)
1. A curiosity gap: raise ONE specific question the viewer now wants answered, and do not answer it in the title.
   "Tejas has 83 jets on order. Why has the IAF received so few?" beats "Tejas Mk1A delivery update".
2. A name they already know, early: the subject (TEJAS, ISRO, BRAHMOS, RAFALE, CHANDRAYAAN, AGNI...) or the
   rival (China, Pakistan, SpaceX, NASA) within the first 30 characters.
3. Stakes or contrast for India: a gap, a race, a deadline, a first, a surprising number. One concrete number
   from the script is stronger than any adjective.
4. Thumbnail words and title do different jobs. Thumbnail = the feeling in 1-3 capital words that names the
   subject ("TEJAS LATE?", "ISRO VS SPACEX", "BRAHMOS 800 KM"). Title = the specific question. Never repeat
   the same words in both.
5. Simple words a class-10 student knows. No jargon, no programme codes unless they are famous.
6. The title must contain the MOST SPECIFIC name of the subject, the word a viewer would type into search:
   the weapon, aircraft, ship class, mission or programme itself (Bagheera, Next Generation Corvette,
   Shenzhou-24, Tejas Mk1A), not only its maker or its service (Adani, Navy, ISRO), followed by the plain
   category word when the name is new to most people ("Bagheera anti-tank missile"). On 23 Nov the channel's
   title "Why did Adani fire two missiles at one tank?" never said Bagheera; a rival's "Adani made 10 km Range
   Anti Tank weapon: Bagheera!" on the same story got 57,000 views. A plain claim with the name and one hard
   number is as good as a question: "Bagheera: Adani's 10 km anti-tank missile. Can it beat Javelin?".

HARD LIMITS
- Every word must be true to the script below. No promise the video does not keep, no invented conflict,
  no "shocking", "exposed", "you won't believe", no fear-mongering. If the script says "planned", do not
  say "done". A click that disappoints lowers retention and the video gets shown less.
- Title max 60 characters, written in English (it is turned into Hinglish later; keep its question and its
  number so they survive). The specific subject name (rule 6) comes within the first 35 characters. Thumbnail text 1-3 words, ENGLISH capitals, must contain the subject's name,
  never only a date or a number.
"""


PACKAGE_BRIEF = ("Write 6 title + thumbnail pairs, each from a DIFFERENT angle: (a) the gap or race with a rival, "
                 "(b) the surprising number, (c) the unanswered why, (d) the deadline or what happens next, "
                 "(e) what it means for an ordinary Indian, (f) your own best idea. Score each 1-10 for "
                 "'would a curious 18-35 year old Indian tap this in a feed of other videos' and 1-10 for "
                 "'the video fully keeps this promise'. Then choose the pair with the highest click score among "
                 "those whose promise score is 9 or 10.\n")


def title_history(recent: list[str], last: int = 8) -> str:
    """Text for the packaging step: the channel's latest titles and the rule not to repeat their sentence shape.

    6 Dec 2026: almost every recent DS Cognition Hub title was a rival comparison ending in a question with one
    capitalised word ("India के 2 aircraft carriers, China के 3: क्या THIRD carrier चाहिए?"), and Edge Cognition's
    were a statement followed by a short question ("NVIDIA Claims 2x AI Speed. Its Score Rose Only 16%. Why?").
    One such title is a good title; a page full of them is what a viewer recognises as machine-made. The facts and the promise rules do not change:
    only the shape of the sentence must vary."""
    titles = [" ".join(str(t).split()) for t in (recent or []) if str(t or "").strip()][-last:]
    if len(titles) < 3:
        return ""
    return ("\nTHE CHANNEL'S LATEST TITLES (oldest first):\n" + "\n".join(f"- {t}" for t in titles) +
            "\nA channel page where every title has the same sentence shape reads as machine-made, and viewers "
            "stop seeing the titles. Name to yourself the shape the last three share (for example 'A has N, B has "
            "M: question?' or 'claim. short question?'). At least four of your options must use a clearly different "
            "shape: a plain claim with the name and one number, a 'how' or 'why' statement, a named person or "
            "company doing something, a single surprising fact with no question mark. Between options within one "
            "click point of each other, choose the shape the channel has not used in these titles. A series rule "
            "above, if there is one, still comes first.\n")


def package(cfg, script: dict, lessons: str = "") -> dict:
    """Write six title + thumbnail pairs from different angles, score them, and return the best one.
    The script itself is not changed, so nothing here can add a fact."""
    body = "\n".join(f"- {s['heading']}: {s['narration']}" for s in script["segments"])
    user = (f"SCRIPT (fact-checked; the only facts you may use):\n{body}\n\n"
            f"Current title: {script.get('title')}\nCurrent thumbnail words: {script.get('thumbnail_text')}\n\n"
            f"{lessons}\n"
            + prompt(cfg, "package_brief", PACKAGE_BRIEF) +
            'For each option also name the ONE emotion its thumbnail should carry, chosen from: "alarm" (a delay, '
            'loss, failure, limit or threat), "doubt" (an open question about a claim or deal), "pride" (an Indian '
            'first, record or success), "rivalry" (India against another country or company), "curiosity" (how or '
            'what something is). It sets the thumbnail\'s colours and which photo of the presenter is used, so it '
            'must match what the script really says.\n'
            'Return JSON: {"options": [{"angle": "...", "title": "...", "thumbnail_text": "...", "emotion": "...", '
            '"click": 0, "promise": 0}], "best": 0, "why": "one sentence"}  ("best" is the index of the chosen option)')
    out = ask_json(cfg["models"]["writer"], prompt(cfg, "package_sys", PACKAGE_SYS), user, 6000, need=("options",))
    opts = out.get("options") or []
    best = int(out.get("best", 0) or 0)

    def usable(o: dict) -> bool:
        t, th = (o.get("title") or "").strip(), (o.get("thumbnail_text") or "").strip().upper()
        try:
            promise = int(o.get("promise", 0))
        except (TypeError, ValueError):
            promise = 0
        # the thumbnail must name what the video is about ('TAXI FLEET?' for a Pony AI video does not)
        return (8 <= len(t) <= 70 and 1 <= len(th.split()) <= 3 and promise >= 9
                and names_subject(th, f"{t} {script.get('title') or ''}", body))

    ok = [o for o in opts if usable(o)]
    if not ok:
        raise ValueError(f"no usable option: {opts[best] if 0 <= best < len(opts) else opts}")
    pick = opts[best] if 0 <= best < len(opts) and usable(opts[best]) else \
        max(ok, key=lambda o: int(o.get("click", 0) or 0))
    title, thumb = pick["title"].strip(), pick["thumbnail_text"].strip().upper()
    emotion = str(pick.get("emotion") or "").strip().lower()
    emotion = emotion if emotion in ("alarm", "doubt", "pride", "rivalry", "curiosity") else None
    return {"title": title, "thumbnail_text": thumb, "emotion": emotion, "why": out.get("why"), "options": opts}


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z][a-z0-9.\-]*[a-z0-9]|[a-z]", text.lower().replace("'s", ""))
    words += [part for w in words for part in re.split(r"[.\-]", w)]   # 'pony.ai' also counts as 'pony'
    return {w.rstrip("s") for w in words if len(w) >= 3} - {"the", "and", "for", "you", "can", "what", "why",
                                                           "how", "who", "new", "has", "that", "this", "not"}


def names_subject(thumb: str, title: str, body: str = "") -> bool:
    """True when the thumbnail words name what the video is about: a word of the title, or a name the script
    uses (a capitalised word inside a sentence, such as Waymo, Tejas or Astra). 'TAXI FLEET?' on a Pony AI
    video names neither."""
    names = " ".join(re.findall(r"(?<=[a-z0-9,;:] )[A-Z][A-Za-z0-9.\-]+", body))
    return bool(_stems(thumb) & (_stems(title) | _stems(names)))


# ------------------------------------------------------------------ 4. fact-check
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(s: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM.findall(s)}


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?।])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def fact_check(cfg, script: dict, evidence: list[dict]) -> tuple[dict, dict]:
    """Independent model checks every sentence against the evidence it cites. Unsupported sentences are removed."""
    ev = {e["id"]: e for e in evidence}
    rows = []
    for si, seg in enumerate(script["segments"]):
        for k, sent in enumerate(split_sentences(seg["narration"])):
            rows.append({"id": f"S{si}.{k}", "seg": si, "text": sent, "evidence": [x for x in seg.get("evidence", []) if x in ev]})
    listing = "\n".join(f"{r['id']} [cites {','.join(r['evidence']) or 'none'}]: {r['text']}" for r in rows)
    sys = ("You are a strict, independent fact-checker for a news/explainer channel. You did not write this script. "
           "Judge each sentence ONLY against the evidence quotes provided (not your own memory).")
    user = f"""EVIDENCE:
{_ev_block(evidence)}

SCRIPT SENTENCES:
{listing}

For every sentence return a verdict:
- "supported": all specific claims are backed by the evidence quotes (any evidence ID counts, not only the cited ones)
- "general": no specific factual claim (connective, explanatory, call to action, widely known definition)
- "view": a sentence that begins "Our read:" or "My take:" (or directly continues one) and states the channel's own
  judgment about facts stated elsewhere in the script, with no specific claim of its own (no number, date, name,
  spec or event that the evidence does not back). A judgment that smuggles in such a claim is "unsupported"
- "unsupported": contains any specific claim (number, date, name, spec, event, comparison) not backed by evidence
- "contradicted": conflicts with the evidence
Return JSON: {{"verdicts": [{{"id": "S0.0", "verdict": "...", "reason": "short"}}]}}"""
    verdicts = {v["id"]: v for v in ask_json(cfg["models"]["checker"], sys, user, 24000)["verdicts"]}

    all_quotes = " ".join(q for e in evidence for q in e["quotes"] + [e["claim"]]).replace(",", "")
    keep: dict[int, list[str]] = {}
    report = {"total": len(rows), "removed": []}
    for r in rows:
        v = verdicts.get(r["id"], {"verdict": "unsupported", "reason": "no verdict"})
        ok = v["verdict"] in ("supported", "general", "view")
        # hard rule: every number spoken must literally appear somewhere in the evidence
        missing = [n for n in _nums(r["text"]) if n not in all_quotes]
        if ok and missing:
            ok, v = False, {"verdict": "unsupported", "reason": f"numbers not in evidence: {missing}"}
        if ok:
            keep.setdefault(r["seg"], []).append(r["text"])
        else:
            report["removed"].append({"sentence": r["text"], **v})
    segs = []
    for si, seg in enumerate(script["segments"]):
        if keep.get(si):
            narration = " ".join(keep[si])
            ks = seg.get("key_stat") or None
            if ks and not (ks.get("value") and _nums(str(ks["value"])) and _nums(str(ks["value"])) <= _nums(narration)):
                ks = None  # a stat card may only show a number that is actually spoken (and fact-checked)
            segs.append({**seg, "narration": narration, "key_stat": ks})
    out = {**script, "segments": segs}
    report["removed_ratio"] = len(report["removed"]) / max(1, report["total"])
    report["words"] = sum(len(s["narration"].split()) for s in segs)
    log.info("fact-check: %d/%d sentences removed, %d words remain", len(report["removed"]), report["total"], report["words"])
    return out, report


# ------------------------------------------------------------------ 5. translate
def translate_hindi(cfg, script: dict) -> dict | None:
    sys = ("You rewrite verified YouTube scripts in HINGLISH: the everyday spoken Hindi of urban India that mass "
           "Hindi explainer channels such as Dhruv Rathee use. It is written in Devanagari, the grammar and "
           "connecting words are simple Hindi, and every technical, modern or formal word stays in English in Latin "
           "letters. It must NOT be shuddh (Sanskritised, textbook or news-bulletin) Hindi. "
           "TEST: would a 16-year-old in Indore, Patna or Jaipur say this word to a friend? If not, use the "
           "English word or a simpler Hindi one. "
           "USE ENGLISH for words like: space, defence, launch, rocket, satellite, mission, technology, research, "
           "test, project, budget, report, government, company, engineer, startup, industry, capability, range, "
           "speed, target, system, design, problem, solution, comparison, important, successful, record, "
           "interesting, actually, basically. "
           "NEVER use: अंतरिक्ष, रक्षा, प्रक्षेपण, उपग्रह, प्रौद्योगिकी, अनुसंधान, परीक्षण, परियोजना, क्षमता, तुलना, "
           "महत्वपूर्ण, उपलब्धि, संस्थान, सिफ़ारिश, अनुशंसा, विश्लेषण, संभावना, तथापि, अतः, एवं, द्वारा, हेतु, उपरांत, "
           "प्रकाशन, स्वचालित. Say space, defence, launch, satellite, technology, research, test, project, "
           "capability, comparison, ज़रूरी / important, achievement, institute, सुझाव / recommendation, analysis, "
           "chance, लेकिन, इसलिए, और, से, के लिए, के बाद instead. "
           "Example of the right voice: 'दोस्तों, SpaceX ने 70 मीटर लंबे booster को हवा में ही पकड़ लिया! अब सवाल ये है "
           "कि ISRO ये technology कब तक ला पाएगा? चलिए, पूरा मामला आसान भाषा में समझते हैं.' "
           "Translate faithfully: add NOTHING, remove nothing, keep every number as Western "
           "digits exactly as in the source, keep names and units. Never convert units or currencies (no "
           "lakh/crore conversion) and never round. "
           "DELIVERY: the narration is read aloud by a voice engine whose energy comes from the wording and "
           "punctuation, so write it the way an excited, credible presenter speaks to a friend: address the "
           "viewer directly (आप, सोचिए, ज़रा देखिए), keep sentences short, turn the source's questions into lively "
           "spoken questions, and use an exclamation mark where the source states a striking fact. Do NOT open with a greeting: the first words of the first segment are the striking fact itself. Open the SECOND segment with 'दोस्तों,' once. You may add such spoken connectors and emphasis words, but never a "
           "new fact, number, name or claim.")
    src = {k: script[k] for k in ("title", "thumbnail_text", "description_intro", "tags")}
    src["comment_question"] = script.get("comment_question", "")
    src["segments"] = [{"heading": s["heading"], "narration": s["narration"],
                        "stat_label": (s.get("key_stat") or {}).get("label", "")} for s in script["segments"]]
    user = ("Rewrite this JSON in that Hinglish. Keep the same keys and segment count. "
            "TITLE: Hinglish, the way people type a search, with the key names in English; keep the source "
            "title's question, its number and its curiosity (do not answer the question or flatten it), and keep the "
            "subject's own name (the weapon, mission, ship or programme) in Latin letters exactly as in the source, "
            "within the first 35 characters "
            "(e.g. 'ISRO का नया rocket कितना powerful है?'). Put ONE key word in CAPITALS for emphasis. "
            "THUMBNAIL_TEXT: copy it unchanged from the source (1-3 English words in capitals). "
            "HEADINGS: short Hinglish questions (e.g. 'Rocket हवा में कैसे पकड़ा?'). "
            "TAGS: return 10-12 tags for Hindi viewers, most important first, covering only what the source tags "
            "cover (add no new subject). Hindi viewers search in three ways, so use all three: (a) the English "
            "names as they are (ISRO, NASA, Voyager 1) plus '<subject> Hindi' and '<subject> latest news'; "
            "(b) romanised Hindi the way people type it (e.g. 'antriksh samachar', 'raksha samachar', "
            "'<subject> kya hai', '<subject> kahan hai'); (c) Devanagari for the main names and the field "
            "(e.g. 'इसरो', 'नासा', 'अंतरिक्ष समाचार', 'रक्षा समाचार'; formal words are fine in tags only, because some people search with them). Each tag 1-4 words, no duplicates.\n\n"
            + json.dumps(src, ensure_ascii=False))
    en_all = set().union(*[_nums(x["narration"]) for x in script["segments"]]) | _nums(script["title"])
    feedback = ""
    for attempt in range(3):
        hi = ask_json(cfg["models"]["writer"], sys, user + feedback, 24000, check=_script_shape)
        segs = hi.get("segments", [])
        if len(segs) != len(script["segments"]):
            log.warning("hindi segment count mismatch (attempt %d)", attempt)
            feedback = f"\n\nYour previous attempt had {len(segs)} segments; there must be exactly {len(script['segments'])}."
            continue
        # Hard rule: Hindi may not contain any number that is absent from the checked English script.
        invented, dropped = {}, {}
        for i, (a, b) in enumerate(zip(script["segments"], segs)):
            en, hn = _nums(a["narration"]), _nums(b["narration"])
            if hn - en_all:
                invented[i] = sorted(hn - en_all)
            if en - hn:
                dropped[i] = sorted(en - hn)
        if invented:
            log.warning("hindi has numbers not in the English script %s (attempt %d)", invented, attempt)
            feedback = ("\n\nYour previous attempt contained numbers that are not in the source: "
                        + json.dumps(invented) + " (segment index -> numbers). Do not convert units or currencies "
                        "(no lakh/crore conversion), do not round, and write every number in the same Western digits as the source.")
            continue
        if dropped:  # usually digits written as words; not a factual risk, so only logged
            log.warning("hindi omits or spells out some source numbers: %s", dropped)
        return {**script, **{k: hi[k] for k in ("title", "thumbnail_text", "description_intro", "tags")},
                "comment_question": hi.get("comment_question") or script.get("comment_question", ""),
                "segments": [{**a, "heading": b["heading"], "narration": b["narration"],
                              "key_stat": ({**a["key_stat"], "label": b.get("stat_label") or a["key_stat"]["label"]}
                                           if a.get("key_stat") else None)}
                             for a, b in zip(script["segments"], segs)]}
    return None


# ------------------------------------------------------------------ 6. image choice
def choose_images(cfg, listing: list[dict]) -> dict:
    sys = ("You pick photographs for a serious defence & space explainer video. For each segment choose up to 3 "
           "candidates that genuinely show the subject being discussed (the actual rocket, aircraft, ship, facility, "
           "organisation building, or a closely related real scene). Reject anything humorous, souvenirs, toys, "
           "merchandise, logos, charts, unrelated subjects, or photos of a different vehicle than the one discussed. "
           "It is better to return fewer images, or none, than a poor match. Prefer variety across segments.")
    user = ("Segments and candidates:\n" + json.dumps(listing, ensure_ascii=False) +
            '\n\nReturn {"picks": {"<segment index>": [candidate i, ...]}} with the best first.')
    return ask_json(cfg["models"]["picker"], prompt(cfg, "images_sys", sys), user, 3000, need=("picks",)).get("picks", {})


def wider_searches(cfg, script: dict) -> list[str]:
    """Broader Commons searches for a script whose own searches left segments without a picture. A library of free
    photos often has the product family and not the exact model, so each name is also tried shorter."""
    asked = [q for s in script["segments"] for q in (s.get("image_queries") or [])]
    names: list[str] = []
    try:
        user = (f"VIDEO TITLE: {script.get('title', '')}\nSEGMENTS:\n- "
                + "\n- ".join(s["heading"] for s in script["segments"])
                + "\n\nALREADY SEARCHED, TOO FEW PHOTOS:\n- " + "\n- ".join(dict.fromkeys(asked))
                + "\n\nGive 6 broader searches of 1-3 words for Wikimedia Commons, the most relevant first: the maker "
                "with the product family (without the exact model), then the kind of object, then a real place or "
                "activity in the story. Name only things this video is about. Return "
                '{"searches": ["...", ...]}')
        names = [str(q) for q in ask_json(cfg["models"]["picker"], "You search a free photo library for a factual "
                                          "video.", user, 1500, need=("searches",))["searches"]][:6]
    except Exception as e:  # noqa: BLE001
        log.warning("wider searches not suggested, shortening the script's own: %s", e)
    main = [x for q in (script["segments"][0].get("image_queries") or [])[:2] for x in visuals.shorter_searches(q)[1:]]
    out = [q.strip() for q in names[:4] + main + names[4:] if q.strip()]
    return [q for q in dict.fromkeys(out) if q not in asked]


def choose_wide_images(cfg, script: dict, listing: list[dict]) -> list[int]:
    sys = ("You pick photographs for a factual explainer video when no photo of the exact subject was found. Each "
           "photo is shown with its own title on screen. Accept a real photo of the same product family, the same "
           "maker's closely related hardware, the organisation's own site, or the kind of object, place or activity "
           "the video is about. Reject logos, charts, screenshots, toys, merchandise, portraits of unrelated people, "
           "a competitor's product, a different country's or company's weapon, vehicle or rocket, and anything a "
           "viewer would take for something it is not. Prefer variety: not several near-identical shots.")
    user = (f"VIDEO TITLE: {script.get('title', '')}\nWHAT IT COVERS: "
            + "; ".join(s["heading"] for s in script["segments"]) + "\n\nPHOTOS:\n"
            + json.dumps(listing, ensure_ascii=False)
            + '\n\nReturn {"picks": [i, ...]} with up to 14, the best first; an empty list if none fits.')
    return ask_json(cfg["models"]["picker"], sys, user, 3000, need=("picks",))["picks"]


def choose_clips(cfg, listing: list[dict]) -> dict:
    sys = ("You pick real video footage (b-roll) for a serious defence & space explainer. For each segment choose at "
           "most 2 candidates whose footage clearly SHOWS the thing discussed: the actual rocket, launch, spacecraft, "
           "aircraft, ship, test, facility, or a closely related real scene. Reject interviews, press conferences, "
           "talking heads, podcasts, promos, title-only or text-heavy videos, unrelated missions, and footage of a "
           "different vehicle or a different country's programme than the one discussed. Wrong footage misleads the "
           "viewer, so when unsure choose nothing: an empty list is a good answer.")
    user = ("Segments and candidates:\n" + json.dumps(listing, ensure_ascii=False) +
            '\n\nReturn {"picks": {"<segment index>": [candidate i, ...]}} with the best first.')
    return ask_json(cfg["models"]["picker"], prompt(cfg, "clips_sys", sys), user, 3000, need=("picks",)).get("picks", {})


# ------------------------------------------------------------------ opening check
BAD_OPEN_EN = re.compile(r"^\W*(imagine|picture this|suppose|what if|think about|think of|have you ever|did you know|"
                         r"let'?s|today|in this video|welcome|hello|friends|so,)\b", re.I)
BAD_OPEN_HI = re.compile(r"^\W*(सोचिए|सोचो|ज़रा सोचिए|जरा सोचिए|कल्पना|मान लीजिए|मान लो|अगर|क्या आप|क्या आपने|नमस्कार|"
                         r"दोस्तों|आज हम|आज के|इस वीडियो|स्वागत)")


def _first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?।])\s+", text.strip(), maxsplit=1)[0]


def opening_ok(text: str, lang: str = "en") -> bool:
    """The cold open must start with a short plain statement of fact, spoken in the first 3-4 seconds (it is also
    the first line of the Short): no 'imagine', no greeting, no question, at most 14 words with a number in English (16 in
    Hinglish, which needs a few more words, and where a name-led fact may stand without a number)."""
    first = _first_sentence(text)
    if first.rstrip().endswith("?") or len(first.split()) > (16 if lang == "hi" else 14):
        return False
    if lang == "hi":      # a name-led fact without a number also works in Hindi ("China एक foreigner भेजेगा...")
        return not BAD_OPEN_HI.match(first)
    return not BAD_OPEN_EN.match(first) and bool(re.search(r"\d", first))


def fix_opening(cfg, script: dict, lang: str = "en", reference: str = "") -> dict:
    """If the cold open does not start with the fact, rewrite that one segment (twice at most). Nothing new may
    be added: only facts already in the script (or, for Hindi, in the English reference) are allowed."""
    seg = script["segments"][0]
    for attempt in range(2):
        if opening_ok(seg["narration"], lang):
            return script
        log.warning("cold open does not start with the fact (%s, attempt %d): %s", lang, attempt + 1,
                    _first_sentence(seg["narration"])[:90])
        if lang == "hi":
            rules = ("Rewrite this Hinglish cold open (same conversational Hinglish, Devanagari with common English "
                     "words in Latin letters). It must say the same things as the ENGLISH REFERENCE and nothing more.")
            src = f"ENGLISH REFERENCE:\n{reference}\n\nCURRENT HINGLISH:\n{seg['narration']}"
        else:
            rules = "Rewrite this cold open. Use only facts and numbers that already appear in the script below."
            src = ("COLD OPEN:\n" + seg["narration"] + "\n\nREST OF THE SCRIPT (facts you may use):\n" +
                   "\n".join(x["narration"] for x in script["segments"][1:]))
        user = (f"{rules}\nRULES: The FIRST sentence states the single most striking fact, with its number, as a "
                "plain statement in 12 words or fewer. It must not be a question, and must not start with "
                "'imagine', 'what if', 'think', a greeting, or their Hindi forms (सोचिए, कल्पना, अगर, मान लीजिए, "
                "दोस्तों, नमस्कार). A question that raises the stakes may come as the second or third sentence. "
                f"Keep it to {55 if lang == 'hi' else 40} words at most.\n\n" + src + '\n\nReturn {"narration": "..."}')
        try:
            new = ask_json(cfg["models"]["writer"], "You edit the opening of a fact-checked news explainer.", user,
                           2000, need=("narration",))["narration"].strip()
            if new:
                seg["narration"] = new
        except Exception as e:  # noqa: BLE001
            log.warning("opening rewrite failed: %s", e)
            break
    if not opening_ok(seg["narration"], lang):
        log.warning("cold open still not fact-first after rewriting (%s)", lang)
    return script


# ------------------------------------------------------------------ Shorts that loop, topic series
def _words(text: str) -> int:
    return len(text.split())


def loop_short(cfg, narration: str, lang: str = "en", seconds: tuple = (20, 35)) -> str:
    """Rewrite one fact-checked segment as a Short voice-over of about 20-35 seconds whose last sentence runs
    straight back into its first, so a viewer who keeps watching sees the loop as one sentence. Only what is
    already in the segment may be said: no new facts, numbers or names."""
    wps = 2.4 if lang == "hi" else 2.6
    lo, hi = int(seconds[0] * wps), int(seconds[1] * wps)
    style = ("Write in the same conversational Hinglish as the input (Devanagari, common English words in Latin "
             "letters)." if lang == "hi" else "Write in plain spoken English.")

    def check(out):
        n = _words(out.get("narration", ""))
        if not lo * 0.8 <= n <= hi * 1.15:
            raise ValueError(f"loop narration is {n} words, wanted {lo}-{hi}")

    user = (f"Turn this segment of a fact-checked news explainer into the voice-over of a YouTube Short that "
            f"LOOPS. {style}\nRULES:\n- {lo} to {hi} words in total.\n- Use only facts, numbers and names that "
            "appear in the segment. Add nothing.\n- Sentence 1 states the single most striking fact as a plain "
            "statement in 12 words or fewer. Not a question, no greeting, not 'imagine' or 'what if'.\n- The LAST "
            "sentence is an unfinished lead-in that the first sentence completes, so when the video restarts the "
            "end and the start read as one sentence. Example: last 'And all of this started because' -> first "
            "'India's Astra missile now hits targets 160 km away.' The last sentence has no full stop.\n- No "
            "'subscribe', no 'link', no 'full video', no sign-off.\n- Also write the Short's TITLE, max 55 "
            "characters, in the same language and script style as the voice-over: it MUST contain the name "
            "viewers already know (the weapon, aircraft, mission, company, country or product) AND the key "
            "number from the segment, as a question or a plain claim. Never a vague title such as 'What did "
            "they report?' or 'Why does it matter?'. No hashtags, no emoji.\n\nSEGMENT:\n" + narration +
            '\n\nReturn {"narration": "...", "title": "..."}')
    out = ask_json(cfg["models"]["writer"], "You write looping YouTube Shorts from fact-checked scripts.", user,
                   2000, need=("narration",), check=check)
    return LoopText(out["narration"].strip(), (out.get("title") or "").strip()[:70])


class LoopText(str):
    """The loop voice-over; .title is the Short's own title (name + number), or "" when none was written."""
    def __new__(cls, text: str, title: str = ""):
        o = super().__new__(cls, text)
        o.title = title
        return o


def pick_series(cfg, title: str, about: str = "") -> str | None:
    """Which topic series (youtube.series in the config) a video belongs to, or None when none fits well."""
    series = (cfg.get("youtube") or {}).get("series") or {}
    if not series:
        return None
    listing = "\n".join(f"- {k}: {v.get('about') or v['title']}" for k, v in series.items())

    def check(out):
        if out.get("series") not in list(series) + [None, "none", ""]:
            raise ValueError(f"unknown series {out.get('series')!r}")

    user = (f"Which ONE of these playlists does this video clearly belong to? If none fits well, answer none.\n"
            f"{listing}\n\nVIDEO TITLE: {title}\nABOUT: {about[:800]}\n\nReturn {{\"series\": \"<key or none>\"}}")
    try:
        k = ask_json(cfg["models"].get("picker") or cfg["models"]["writer"], "You sort videos into playlists.",
                     user, 500, need=("series",), check=check).get("series")
    except Exception as e:  # noqa: BLE001
        log.warning("series pick failed: %s", e)
        return None
    return k if k in series else None


# ------------------------------------------------------------------ viewer value check
VALUE_SYS = ("You review explainer-video scripts for one thing only: what the viewer gets. You did not write this "
             "script and you owe it nothing. The channel exists so that viewers understand a subject and leave "
             "with something they can use: a clear idea, and a sense of where the opportunity for them is. "
             "Score what is on the page, strictly; a 5 is rare.")


def number_heavy(script: dict) -> list[str]:
    """Headings of the segments of a guide that read out too many figures (31 Dec 2026: the Jetson guide was mostly
    a list of numbers). Model and version numbers count too, so the limits leave room for a few."""
    return [s.get("heading", "") for s in script["segments"]
            if len(re.findall(r"(?<![\w.])\d[\d,.]*", s["narration"])) > (5 if s.get("part") == 3 else 3)]


def value_check(cfg, script: dict, recent_titles: list[str], fmt: dict | None = None) -> dict:
    """An independent look at the checked script before it is produced (added 4 Dec 2026). Views came from
    Shorts but viewers left the long videos in under a minute and did not subscribe, and the analysis loop only
    saw that afterwards. This asks, before publishing: would a newcomer understand it, does it give them
    something to use, is every sentence earning its place, and is it different from the last videos?
    Returns {"scores": {...}, "overall": float, "fix": str}. Facts are not judged here (fact_check does that)."""
    body = "\n".join(f"[part {seg.get('part', 0)}] {seg.get('heading', '')}: {seg['narration']}"
                     for seg in script["segments"])
    mission = " ".join(str(cfg["channel"].get("mission") or cfg["channel"]["niche"]).split())
    user = (f"CHANNEL PURPOSE: {mission}\n"
            + (f"SERIES: {fmt.get('name')}\n" if (fmt or {}).get("name") else "")
            + f"TITLE: {script.get('title', '')}\n\nSCRIPT:\n{body}\n\n"
            "THE CHANNEL'S LAST VIDEOS (titles):\n- " + "\n- ".join(recent_titles[-10:] or ["(none)"]) + "\n\n"
            "Score each from 1 (poor) to 5 (excellent):\n"
            "- takeaway: after one viewing, could a newcomer say in one sentence what they learned, and does the "
            "script deliver what its title promises early?\n"
            "- opportunity: does the viewer leave with something concrete to use: a named company, programme, "
            "skill, role, tool or next step that fits the channel's purpose, not a vague 'there are opportunities'?\n"
            "- density: does every sentence earn its place (no filler, no repetition, no list of facts without a "
            "point, terms explained when they first appear)?\n"
            "- freshness: is the angle clearly different from the last videos listed (not the same comparison, "
            "the same question or the same conclusion again)?\n"
            "- engagement: would someone who did not need this information keep watching? Is there one real "
            "person, team or concrete example that the script returns to, so that the facts happen to someone; is "
            "every question the script asks (above all the opening one) answered directly later; is each term "
            "explained when first used; is there at least one moment of surprise that is set up before it lands? "
            "A correct, well-ordered list of facts with none of these is a 2.\n"
            'Return JSON: {"scores": {"takeaway": n, "opportunity": n, "density": n, "freshness": n, "engagement": n}, '
            '"fix": "the two or three most useful concrete changes for a rewrite, in plain sentences; each must be '
            'doable from facts already in the script or by cutting; never ask for new facts", '
            '"best_line": "the single sentence a viewer would repeat to a friend, copied from the script"}')
    out = ask_json(cfg["models"]["checker"], VALUE_SYS, user, 3000, need=("scores",))
    scores = {k: max(1, min(5, int(out["scores"].get(k, 3)))) for k in ("takeaway", "opportunity", "density", "freshness", "engagement")}
    return {"scores": scores, "overall": round(sum(scores.values()) / len(scores), 2),
            "fix": str(out.get("fix") or "").strip(), "best_line": str(out.get("best_line") or "").strip()}


# ------------------------------------------------------------------ distribution drafts
def distribution(cfg, script: dict, link: str, fmt: dict | None = None) -> dict:
    """Ready-to-post drafts for the places the automatic posts do not reach (added 4 Dec 2026): LinkedIn,
    Telegram, an Instagram carousel and a community post. Built only from the checked script, so no new facts.
    They go into the daily kit; a person posts them (Telegram is posted automatically when its secrets exist)."""
    body = "\n".join(f"{seg.get('heading', '')}: {seg['narration']}" for seg in script["segments"])
    ch = cfg["channel"]
    d = cfg.get("distribution") or {}
    user = (f"CHANNEL: {ch['name']}. {' '.join(str(ch.get('mission') or ch['niche']).split())}\n"
            f"VIDEO TITLE: {script.get('title', '')}\nVIDEO LINK: {link}\n"
            f"POSTS ARE WRITTEN IN: {d.get('language', 'English')}\n\nCHECKED SCRIPT (the only facts you may use):\n"
            f"{body}\n\n"
            "Write drafts that work ON each platform without needing the video, and that a reader would save or "
            "forward. Use only facts from the script, keep every number exactly as written, and add no opinion "
            "presented as the author's personal experience. No hype words, at most three hashtags where hashtags "
            "are asked for, and no invented openings, salaries or deadlines.\n"
            "Return JSON:\n"
            '{"linkedin": "120-180 words for an engineer audience: line 1 a concrete fact or question that stops '
            'the scroll; then 3-4 short lines of substance; then one line on what this opens up for engineers or '
            'students; then one question to the reader. Do NOT include the link (it is added as the first '
            'comment). End with up to three hashtags",\n'
            ' "telegram": "50-80 words: the one fact, why it matters to the reader, and what they can look up or '
            'do next; no hashtags; the link is added automatically",\n'
            ' "carousel": ["6 slides for an Instagram or LinkedIn carousel, each max 22 words: slide 1 the hook, '
            'slides 2-5 one idea each with its number, slide 6 the takeaway and a question"],\n'
            ' "community_title": "a plain, specific title for a forum or community post, no clickbait, max 90 '
            'characters",\n'
            ' "community_body": "80-130 words that give the substance itself (what, the numbers, what is unknown) '
            'and end by asking readers for their own experience or data; written to be useful even if nobody '
            'clicks; no link, no self-promotion"}')
    out = ask_json(cfg["models"]["picker"], "You write accurate, plain social posts for an educational channel.",
                   user, 4000, need=("linkedin", "telegram"))
    if not isinstance(out.get("carousel"), list):
        out["carousel"] = []
    return out


# ------------------------------------------------------------------ edit pass
EDIT_SYS = ("You are a script editor for a spoken explainer video. You improve an existing, fact-checked script by "
            "cutting, reordering and rewording. You keep what works. You never add a fact, number, name or claim "
            "that is not in the evidence, and you never invent a person, a quote or a detail.")


def _edit_entries(raw, n: int) -> dict[int, dict]:
    """The editor's reply as {segment number: entry}. On 6 Dec 2026 the edit pass failed in three dry runs of
    six with "edit returned segments []": the entries came back without the "i" field, so none was recognised
    and the run wrote a new draft that ignored the reviewer's notes. Accepted now: entries as JSON strings, a
    mapping keyed by segment number, the number under "i", "index", "segment" or "id", and, when there is exactly
    one entry per segment and none carries a number, the entries in order."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    if isinstance(raw, dict):
        raw = [{**v, "i": k} for k, v in raw.items() if isinstance(v, dict)]
    if not isinstance(raw, list):
        return {}
    items = []
    for e in raw:
        if isinstance(e, str):
            try:
                e = json.loads(e)
            except json.JSONDecodeError:
                continue
        if isinstance(e, dict):
            items.append(e)
    out, unnumbered = {}, 0
    for e in items:
        num = next((str(e[k]).strip().lstrip("Ss[").rstrip("]") for k in ("i", "index", "segment", "id")
                    if k in e and str(e[k]).strip().lstrip("Ss[").rstrip("]").isdigit()), None)
        if num is None:
            unnumbered += 1
        else:
            out[int(num)] = e
    if unnumbered == len(items) == n:          # no numbers at all, one entry per segment: they are in order
        return dict(enumerate(items))
    return out


def revise(cfg, script: dict, notes: str, evidence: list[dict], fmt: dict | None = None) -> dict:
    """Edit the checked first draft against the value reviewer's notes and return the script in the same shape.
    Segment count, order and part numbers stay, so chips, chapters, pictures and the Short are unaffected; only
    heading, narration, cited evidence and the on-screen number of each segment may change, plus the title."""
    segs = script["segments"]
    listing = "\n".join(f"[{i}] part {seg.get('part', 0)} | heading: {seg.get('heading', '')}\n    {seg['narration']}"
                        for i, seg in enumerate(segs))
    words = sum(_words(seg["narration"]) for seg in segs)
    user = (f"EVIDENCE (the only facts you may use):\n{_ev_block(evidence)}\n\n"
            + (f"SERIES: {fmt.get('name')}\n" if (fmt or {}).get("name") else "")
            + f"TITLE: {script.get('title', '')}\n\nTHE DRAFT, by segment:\n{listing}\n\n"
            f"THE REVIEWER'S NOTES:\n{notes.strip()}\n\n" + ENGAGE + sources_block(evidence) +
            "EDIT THE DRAFT. Rules:\n"
            "- Do every note that can be done from the evidence or by cutting. Where a note asks for something the "
            "evidence does not hold, cut the weak passage instead.\n"
            f"- Keep all {len(segs)} segments, in this order, with the same part numbers. Segment 0 stays the cold "
            "open: its first sentence is the most striking verified fact in 12 words or fewer, its second the short "
            "answer, and any question it asks must be answered in plain words later. The last segment stays the "
            "recap and keeps the closing call to action word for word. The view in it (\"My take:\" or \"Our "
            "read:\") and the point against it stay where they are, right before the call to action.\n"
            "- Leave a sentence alone unless a note or the rules below give a reason to change it. Do not paraphrase "
            "for its own sake, and do not introduce new faults: every sentence you write must be a complete, "
            "natural spoken sentence.\n"
            "- Cut: any sentence about the script or its sources having no data, repeated facts, reference codes, "
            "lists of places the viewer cannot use, and a second definition of a term.\n"
            "- If the draft follows one person, team or example, stay with it to the end; do not switch to another "
            "example that does not apply to it.\n"
            "- Keep every number, unit, date and name exactly as the evidence gives it, with its attribution.\n"
            f"- Total length within 10% of {words} words; no segment longer than it is now by more than 15 words.\n"
            'Return JSON: {"title": "the title, changed only if a note requires it", "changes": ["what you changed, '
            'one short line each"], "segments": [{"i": 0, "heading": "...", "narration": "...", "evidence": ["E1"], '
            '"key_stat": {"value": "a number spoken in this segment or null", "label": "..."}}]}  '
            "with one entry for EVERY segment, in order.")
    def shape(reply: dict) -> None:   # a reply in the wrong shape is asked for again (ask_json retries on ValueError)
        got = _edit_entries(reply.get("segments"), len(segs))
        if set(got) != set(range(len(segs))):
            raise ValueError(f"edit returned segments {sorted(got)} for a {len(segs)}-segment script")

    out = ask_json(cfg["models"]["writer"], EDIT_SYS, user, 16000, need=("segments",), check=shape)
    edits = _edit_entries(out["segments"], len(segs))
    if set(edits) != set(range(len(segs))):
        raise ValueError(f"edit returned segments {sorted(edits)} for a {len(segs)}-segment script")
    new = json.loads(json.dumps(script))
    new.pop("value", None)
    for i, seg in enumerate(new["segments"]):
        e = edits[i]
        if not isinstance(e.get("narration"), str) or not e["narration"].strip():
            raise ValueError(f"edit left segment {i} without narration")
        seg["narration"] = e["narration"].strip()
        seg["heading"] = (e.get("heading") or seg.get("heading") or "").strip()
        if isinstance(e.get("evidence"), list) and e["evidence"]:
            seg["evidence"] = e["evidence"]
        if "key_stat" in e:
            seg["key_stat"] = e["key_stat"]
    if isinstance(out.get("title"), str) and 8 <= len(out["title"].strip()) <= 70:
        new["title"] = out["title"].strip()
    log.info("edit pass: %s", "; ".join(str(c) for c in (out.get("changes") or [])[:8])[:900])
    return new
