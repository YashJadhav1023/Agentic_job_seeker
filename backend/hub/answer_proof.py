"""Is an answer of the language model proven by the line of the profile it points to?

A question or a sentence that names several things is taken apart: each part has to stand in one line of its own, and what is
said of all of them has to stand there with each ("in production using A, B and C"). Two half-true lines never make a true one.

may_ask_model() keeps questions away from the model that a profile can not answer. supports() works the answer out from the
quoted line itself (yes or no, a number, a choice, a value) and compares: the model's own opinion never counts.
prose_ok() checks every statement of a written text against single statements of the profile.

Shared words are not enough: "Hired 3 AWS certified engineers" holds every word of "I am AWS certified". _fits() compares who did
it, whether he did it or it was done to him, and what it was done to.

The rule that keeps this safe without long lists: a word of the question, the choice or the text that the line does not say
is a doubt, and a doubt goes to the owner. The word groups below only save questions; a missing word costs one.

Pure functions: no page, no database, no model."""
from __future__ import annotations

import json
from datetime import date
import re
from functools import lru_cache
from typing import NamedTuple

import question_canonical as qc
import question_meaning as qm
from question_canonical_data import SKILLS
from screening_answers import ALIASES, skill_key

# ------------------------------------------------------------------------------------------------ words
_STOP = frozenset("""a an the this that these those it its i me my myself you your yours do does did have has had having be been being is are was were hold possess got
am to of in on at by with for into and or as so there any some ever please kindly what which who whom whose how when where whether also""".split())
_GENERIC = "experience use work know knowledge familiar familiarity exposure utilise"  # any real use of a thing covers these words
_GROUPS = """migrate move port|build create write author develop implement|configure setup install configuration|run operate maintain administer manage administration management
lead head leadership|solve resolve fix troubleshoot|certify certification certificate certified certifications|licence license licensed|company employer organisation organization firm
people person persons employee employees staff member members|willing open ready happy comfortable prepared|customer client|cut reduce lower decrease
document documentation|virtualise virtualize virtualisation virtualization|automate automation|deploy deployment|motivate motivation|strength strong|proud pride
accomplish accomplishment achieve achievement|incident outage|driving driver drive""".replace("\n", "|").split("|")
_IRREGULAR = dict(used="use", using="use", uses="use", built="build", ran="run", led="lead", wrote="write", written="write", held="hold", kept="keep", took="take", taken="take", gave="give",
                  given="give", made="make", grew="grow", taught="teach", brought="bring", began="begin", oversaw="oversee", won="win", cut="cut", set="set",
                  spoke="speak", spoken="speak", chose="choose", chosen="choose", found="find", knew="know", known="know", drove="drive", left="leave", sold="sell", paid="pay", sent="send", told="tell",
                  heard="hear", saw="see", met="meet", bought="buy", spent="spend", dealt="deal", lost="lose", went="go", got="get", shown="show")
_VERBS = frozenset("""migrate build write create develop implement configure install run operate maintain administer manage lead solve resolve fix automate
deploy use work handle help set keep take give make grow teach bring begin oversee win cut design test monitor support improve reduce achieve
hold speak choose find drive sell own serve clean train mentor release scale secure troubleshoot integrate operate analyse analyze plan report""".split())
# A line with one of these does not say that he did it himself, or that it is done.
_WEAK_WORDS = """help assist support shadow observe learn study course training tutorial theory plan want hope aim goal interest intend aspire look seek wish target would
could should colleague friend father mother brother sister wife husband vendor pending expired lapsed progress preparing prepare except without unless until almost nearly attempt try fail
beginner basic basics partly other others they he she his her their"""
_NEGATIVE = frozenset("not no never none neither nor cannot without nothing nobody zero non lack lacks lacking".split())
_NUMBER_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_UNITS = {"yr": "year", "yrs": "year", "mos": "month", "%": "percent", "percentage": "percent", "apis": "api"}
# Product names that are ordinary words too: only a capital letter makes them the product.
_ALSO_WORDS = frozenset("""r c go rest safe express shell less flux glue unity spring chef puppet vault consul nomad apex exchange hive helm packer bamboo jest
athena oracle flask spark loki mocha soap swift rust ruby rails nexus cucumber julia dart excel react vault""".split())
_PLAIN_SKILLS = frozenset("cloud networking sales marketing accounting agile windows api apis qa ai soc waterfall".split())  # the word means the skill


def _suffix(word: str) -> str:
    word = _IRREGULAR.get(word, word)
    word = re.sub(r"is(e[ds]?|ing|ations?)$", r"iz\1", word) if len(word) > 6 else word
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for end in ("ing", "ed", "ion"):
        cut = word[:-len(end)]
        if word.endswith(end) and len(cut) >= (5 if end == "ion" else 3) and re.search(r"[aeiouy]", cut):
            word = cut[:-1] if len(cut) > 3 and cut[-1] == cut[-2] and cut[-1] not in "lsz" else cut
            break
    return word[:-1] if word.endswith("e") and len(word) > 3 else word


_GROUP_OF = {_suffix(w): _suffix(g.split()[0]) for g in _GROUPS for w in g.split()}


def _stem(word: str) -> str:
    if word in ("engineers", "developers"):
        return _GROUP_OF["peopl"]  # "4 engineers" are people, "Platform Engineer" is a title
    base = _suffix(word)
    return _GROUP_OF.get(base, base)


_GENERIC_STEMS = frozenset(_stem(w) for w in _GENERIC.split())
_VERB_STEMS = frozenset(_stem(w) for w in _VERBS)
_WEAK = frozenset(_stem(w) for w in _WEAK_WORDS.split())
_YEARS = frozenset(("year", "month", "week", "day", "percent"))


def _token(skill: str) -> str:
    return re.sub(r"[^a-z0-9+#]+", "_", skill_key(skill)) or skill


_NAMES = {s: _token(s) for s in (*SKILLS, *ALIASES) if s not in _PLAIN_SKILLS and s not in ("driving",)}
_NAME_TOKENS = frozenset(_NAMES.values())
# Who used the first has used the second. Never the other way round, never for a No, and only names that mean nothing else.
_IMPLIES = {"eks": ("kubernetes", "aws"), "aks": ("kubernetes", "azure"), "gke": ("kubernetes", "gcp"), "fastapi": ("python",), "django": ("python",),
            **dict.fromkeys(("ec2", "cloudformation", "cloudwatch", "fargate"), ("aws",)), **dict.fromkeys(("jenkins", "gitlab_ci", "github_actions", "circleci", "travis_ci"), ("ci_cd",))}
_LEXER = re.compile(r"(?P<name>(?<![\w.+#@/])(?:" + "|".join(re.escape(s) for s in sorted(_NAMES, key=len, reverse=True)) + r")(?![\w+#@]))"
                    r"|(?P<number>(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?(?![^\W\d_]))|(?P<percent>%)|(?P<word>[^\W_]+(?:[.&'][^\W_]+)*)", re.I)


class _Word(NamedTuple):
    stem: str
    raw: str
    also: tuple = ()  # the words inside a longer name: "infrastructure as code" also says infrastructure and code
    sep: str = " "    # what stands between this word and the next one


@lru_cache(maxsize=4096)
def _lex(text: str, names: bool = False) -> tuple:
    """The words of a text by meaning. names: ordinary words that are products too ("go") are meant as the product here."""
    text = qm.clean(text).replace("\u2019", "'").replace("*", " ")
    text = re.sub(r"(?i)\bset(?:ting)? up\b", "setup", re.sub(r"(?i)n't\b", " not", re.sub(r"(?i)\bcan(?:'t|not)\b", "can not", re.sub(r"(?i)\bwon't\b", "will not", text))))
    text = re.sub(r"(?i)\b(i|you|we|they|it|he|she)'(?:m|re|ve|ll|d|s)\b|'s\b", r"\1", text)
    out, ends = [], []
    for m in _LEXER.finditer(text):
        ends.append(m.span())
        raw = m[0]
        low = raw.casefold()
        if m["name"]:
            first = not text[:m.start()].strip(" -\u2022(\"'") or re.search(r"[.!?]\s*$", text[:m.start()])
            if low in _ALSO_WORDS and not names and (raw.islower() or low == "go" and re.match(r"\s+(?:to|live|through|over)\b", text[m.end():]) or first and low in ("go", "rest", "express", "spring", "exchange", "safe", "less")):
                out.append(_Word(_stem(low), raw))
            else:
                parts = tuple(_UNITS.get(w, _stem(w)) for w in re.split(r"[^a-z0-9+#]+", low) if len(w) > 1 and w not in _STOP and (w not in SKILLS and w not in ALIASES or w.rstrip("s") in _PLAIN_SKILLS))
                out.append(_Word(_NAMES[low], raw, (parts if " " in low else ()) + _IMPLIES.get(_NAMES[low], ())))
        elif m["number"]:
            out.append(_Word("#" + format(float(raw.replace(",", "")), "g"), raw))
        elif m["percent"]:
            out.append(_Word("percent", raw))
        elif low in _NUMBER_WORDS and (low != "one" or re.match(r"\W+(?:years?|months?|weeks?|days?|person|people)\b", text[m.end():], re.I)):
            out.append(_Word("#" + _NUMBER_WORDS[low], raw))
        else:
            out.append(_Word(_UNITS.get(low, _stem(low)), raw))
    return tuple(w._replace(sep=text[ends[i][1]:ends[i + 1][0]] if i + 1 < len(ends) else "") for i, w in enumerate(out))


_STOP_STEMS = frozenset(_STOP) | {_stem(w) for w in _STOP}


def _hard(words) -> frozenset:
    """The words that carry the meaning: everything but small words and general words for having used something."""
    return frozenset(w.stem for w in words if w.stem not in _STOP_STEMS and w.stem not in _GENERIC_STEMS)


@lru_cache(maxsize=8192)
def _meaning(text: str, names: bool = False) -> frozenset:
    return _hard(_lex(text, names))


def _all(words) -> frozenset:
    return frozenset(s for w in words for s in (w.stem, *w.also))


def _itself(words) -> tuple:
    """Without what a name implies: "I have never used EKS" says nothing about Kubernetes or AWS."""
    return tuple(w._replace(also=tuple(s for s in w.also if s not in _IMPLIES[w.stem])) if w.stem in _IMPLIES else w for w in words)


# ------------------------------------------------------------------------------------------------ the profile, line by line
class _Clause(NamedTuple):
    text: str
    words: tuple
    says: frozenset
    verb: bool
    doubt: bool = False   # "My colleague migrated X and built Y": the second half is not his either
    body: tuple = ()      # the words without the label of the line
    topic: frozenset = frozenset()  # what a note says it is about: "Note on Oracle: I used PostgreSQL" is no word about using Oracle


class _Line(NamedTuple):
    text: str
    plain: str            # normalised, with spaces around it, to find a quote
    label: str            # "" for a sentence
    value: str
    clauses: tuple
    around: tuple         # what it stands under, each part whole: the title, the employer, the dates
    kind: str             # flag | duration | list | value | prose
    whole: frozenset      # the line and each of its sentences, to know a copied one


_NEXT_VERB = re.compile(r"(?:(?:i|also|then|later|have|has|had|successfully)\s+)*([a-z]+)", re.I)
_JOINT = re.compile(r"\s*,\s*(?:(?:and|then|but|where|which)\s+)?|\s+(?:and|but|then|while|whereas|where|which)\s+", re.I)
# "... but the company owns the drill": somebody else begins a statement of his own
_NEW_SUBJECT = re.compile(r"(?:the|our|my|his|her|their|a|an) (?:[\w-]+ ){1,3}?(?:is|are|was|were|has|had|does|did|[a-z]+s|[a-z]+ed) \w", re.I)


def _is_verb(word: str) -> bool:
    low = word.lower()
    return low in _IRREGULAR and low not in ("known", "using", "uses", "set", "cut", "left") or low.endswith("ed") and len(low) > 4 and low not in ("need", "based", "hundred", "preferred", "required", "related", "advanced", "skilled", "certified", "interested", "excited", "impressed", "inspired") \
        or low == "setup"


def _does(word: _Word) -> bool:
    return word.stem in _VERB_STEMS or _is_verb(word.raw) or word.raw.lower() in ("am", "have", "is", "are", "was", "were")


_TITLE_WORDS = frozenset(_stem(w) for w in "engineer engineers developer developers administrator admin architect manager analyst consultant specialist technician lead head intern trainer team".split())


def _does_first(words: tuple, i: int) -> bool:
    """A verb and not the same word in a title: "Support Engineer"."""
    word, after = words[i], words[i + 1:i + 2]
    if not i and word.stem in _VERB_STEMS and after and after[0].stem in _NAME_TOKENS and not any(w.stem in _TITLE_WORDS for w in words[1:5]):
        return True  # "Monitor Linux servers", not "Lead AWS Engineer"
    return _is_verb(word.raw) or word.stem in _VERB_STEMS and (word.raw.islower() or not i and not (after and after[0].raw[:1].isupper()))


def _split(text: str) -> list[str]:
    return [part for part, _ in _statements(text)]


def _statements(text: str) -> list[tuple[str, bool]]:
    """One verb with what belongs to it, and whether the sentence says something else before: "Migrated X and built Y" are two."""
    text = re.sub(r"(?i)\bset up\b", "setup", text)
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+(?=[\"'(]?[A-Z0-9])|\s*[;\n]\s*|\s\|\s", text):
        start, before = 0, []
        for m in _JOINT.finditer(sentence):
            follows = _NEXT_VERB.match(sentence, m.end())
            if follows and m.start() > start and (_is_verb(follows[1]) or re.match(r"(?:i|it|this) ", sentence[m.end():], re.I)
                                                  or re.search(r"\b(?:but|while|whereas)\s+$", m[0], re.I) and _NEW_SUBJECT.match(sentence, m.end())):
                out.append((sentence[start:m.start()], False if follows[0].lower().startswith("i ") else any(before)))
                before.append(_not_his(sentence[start:m.start()]))
                start = m.end()
        out.append((sentence[start:], any(before) and not re.match(r"i\s", sentence[start:], re.I)))
    return [s for s in out if s[0].strip()]


def _not_his(part: str) -> bool:
    """The words before the first verb deny it, only wish it or name somebody else; they count for the rest of the sentence too."""
    first = part.split()
    first = first[:next((i for i, w in enumerate(first) if _is_verb(w)), 0)]
    return any(w.lower() in _NEGATIVE or _stem(w.lower()) in _WEAK for w in first) or bool(re.search(r"\b(?:who|whom)\b", part, re.I))


def _clauses(text: str, names: bool = False) -> tuple:
    out = []
    for part, doubt in _statements(text):
        words = _lex(part, names)
        if any(w.raw.lower() in _NEGATIVE for w in words):
            words = _itself(words)
        if words:
            out.append(_Clause(part, words, _all(words), any(_does_first(words, i) for i in range(len(words))), doubt, words))
    return tuple(out)


def _parts(text: str) -> tuple:
    """"AWS DevOps Engineer at CloudCo" -> the title, the title without its first word, the employer."""
    out = []
    for part in re.split(r",|\bat\b|\s[-\u2013|]\s", text):
        words = [w for w in _lex(part) if w.stem not in _STOP_STEMS]
        out += [frozenset(w.stem for w in words[i:]) for i in ((0, 1) if len(words) > 2 else (0,)) if words]
    return tuple(out)


def _norm(text) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", str(text or "").lower()).strip()


_TITLES = re.compile(r"(?:#+\s*(?P<title>.+)|(?P<plain>(?:(?:work|professional|employment|relevant|technical|key|core|personal|side|academic|additional) )*"
                     r"(?:experience|employment|history|projects?|education|certifications?|certificates|skills|summary|profile|languages|awards|details|interests|publications)):?)\s*", re.I)
_WORK_TITLE = re.compile(r"\b(?:experience|employment|work history|career)\b", re.I)
_DATED = re.compile(r"\b(?:19|20)\d\d\b.*|\bpresent\b", re.I)
# "Job 2 tools" is what he used there. The tools of a project may be those of a colleague: his own part says what he did.
_LIST_LABEL = re.compile(r"job \d{1,2} (?:tools|technologies|tech stack)|(?:(?:technical|key|core|main|primary|it|other|all) )*(?:skills?|technologies|tools?|tech stack|skill set)(?: (?:and|&) (?:tools|technologies|skills))?", re.I)
# "Monitoring: Prometheus, Grafana": the label is only the name of a kind of tool, and everything behind it is a tool.
_KIND_LABEL = re.compile(r"(?:(?:cloud|monitoring|observability|logging|alerting|scripting|programming|coding|languages?|containers?|containeri[sz]ation|orchestration|ci ?/ ?cd|ci|cd|databases?|operating systems?|os|version control|source control|"
                         r"configuration management|infrastructure as code|iac|automation|networking|web servers?|frameworks?|platforms?|tools?|technologies|services|devops|testing|build|deployment|and|&)(?:\s*[,/]\s*|\s+|$))+", re.I)


def _names_tools(label: str, value: str) -> bool:
    return bool(_KIND_LABEL.fullmatch(label.strip())) and _only_tools(value)


def _only_tools(text: str) -> bool:
    things = [t for t in re.split(r"\s*[,;|/()]\s*|\s+(?:and|&)\s+", text.strip(" .")) if t]
    return bool(things) and all(len(words := _lex(t, True)) == 1 and words[0].stem in _NAME_TOKENS for t in things)


def _listed(value: str) -> list[str]:
    """The things of a list; "Kubernetes (EKS)" are two, "Kafka (learning)" stays one that is no tool."""
    return re.split(r"[,;|/]|\band\b", re.sub(r"\s*\(([^()]*)\)", lambda m: f", {m[1]}" if _only_tools(m[1]) else m[0], value))


_SKILLS_TITLE = re.compile(r"(?!.*\b(?:learn\w*|want\w*|wish\w*|target|missing|gaps?|plan\w*|improve|future|required|needed|without|no)\b).*\b(?:skills?|technologies|tech stack)\b", re.I)
_NO_USE = re.compile(r"\b(?:only|just|read|learn\w*|course|basics?|theor\w*|plan\w*|want\w*|wish|none|not|no|never|yet|beginner|interest\w*|colleague|team|vendor|manager|others?|training|stud(?:y|ied|ying)|exam|certif\w*|familiar|exposure|awareness|wanted|asked|required|hobby|unfamiliar|zero|didn't|haven't|don't|isn't|aren't|won't|can't|couldn't)\b|\b0(?:\.0+)?\s*(?:yrs?|years?|months?|mos?)\b", re.I)
_TOOL_WORK = re.compile(r"\s+(?:administration|scripting|programming|development|automation|clusters?|servers?|pipelines?|modules?)$", re.I)


def _evidence(label: str, value: str) -> list[tuple[str, str, str]]:
    """"Terraform: used for the network setup" in a list of skills -> (kind, label, value) of what that says about him."""
    plain = _TOOL_WORK.sub("", label)
    if not _only_tools(plain) or _NO_USE.search(value) or not re.search(r"[a-z]{3}", value, re.I):
        return []
    out = [("list", "Skills", plain)]
    first = _lex(value)
    if plain != label:
        out.append(("prose", "", f"I have experience with {label}."))
    if plain == label and "(" not in label and first and first[0].raw.lower() != "i":
        how = re.sub(r"^used?\s+", "", value, flags=re.I)
        if how != value or not _is_verb(first[0].raw):
            how = how if re.match(r"(?:for|in|to|at|on|by|during|with)\b", how, re.I) else f"for {how[0].lower() if how[1:2].islower() else how[0]}{how[1:]}"
            out.append(("prose", "", f"I used {label} {how.rstrip(' .')}."))
    return out


_AMOUNT = re.compile(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|months?|days?|weeks?|%|percent)?\.?", re.I)
_NOTE_LABEL = re.compile(r"(?:(?:a|my|short|other) )*(?:notes?|remarks?|comments?|details?|more) (?:on|about|to|for)\b", re.I)


def _from_json(line: str) -> list[str]:
    """The stored facts are one long JSON line. Read as one line, every word would stand beside every other word."""
    try:
        data = json.loads(line)
    except ValueError:
        return [line]

    def flat(key: str, value) -> list[str]:
        if isinstance(value, dict):
            return [x for k, v in value.items() for x in flat(f"{k} years" if key == "skill_years" else str(k), v)]
        if isinstance(value, list):
            value = ", ".join(map(str, value))
        value = {True: "Yes", False: "No"}.get(value, value) if isinstance(value, bool) else value
        unit = re.search(r"[_ ](days|years|percent)$", key)
        return [f"{re.sub(r'[_ ](?:days|years|percent)$', '', key).replace('_', ' ')}: {value}{' ' + unit[1] if unit else ''}"]
    return flat("", data) if isinstance(data, dict) else [line]


@lru_cache(maxsize=16)
def _profile(data: str) -> tuple:
    from master_profile_facts import whose_lines
    out, header, work, skills = [], (), False, 0
    for other, raw in whose_lines(str(data or "")):
        if other:
            continue  # what a reference or his wife has and does proves nothing about him
        for line in _from_json(raw.strip()) if raw.strip().startswith("{") else [raw]:
            line = qm.clean(line).replace("**", "")
            bullet = bool(re.match(r"[-\u2022\u25cf\u25aa*]\s*", line))
            text = re.sub(r"^[-\u2022\u25cf\u25aa*]\s*", "", line)
            if not text:
                continue
            title = None if bullet else _TITLES.fullmatch(text)
            if title:
                level = len(text) - len(text.lstrip("#")) or 1
                skills = skills if skills and level > skills else level if _SKILLS_TITLE.match(text.lstrip("# ")) else 0
                work, header = bool(_WORK_TITLE.search(text)), ()
                continue
            asked = re.fullmatch(r"(?:\[[^\]]*\] )?Q: (.+?) \| A: (.+)", text)
            named = asked or re.fullmatch(r"([^:.!?|]{2,80}):\s+(\S.*)", text)
            if named and not asked and len(named[1].split()) > 8:
                named = None
            label, value = (named[1].strip(), named[2].strip()) if named else ("", text)
            kind = "prose"
            if label:
                kind = ("flag" if re.fullmatch(r"(?:yes|no|true|false)\.?", value, re.I) else "duration" if _AMOUNT.fullmatch(value) else
                        "list" if _LIST_LABEL.fullmatch(label) or _names_tools(label, value) else "value" if asked or (len(value.split()) <= 6 or value.count(",") >= 2) and not re.match(r"I(?: |'|\u2019)", value) else "prose")
            clauses = _clauses(value, kind == "list")
            if label:
                own = _itself(_lex(label, kind == "duration"))
                clauses = tuple(c._replace(text=f"{label}: {c.text}", topic=_all(own)) if kind == "prose" and (_NOTE_LABEL.match(label) or _first_verb(c.body) is not None)
                                else _Clause(f"{label}: {c.text}", own + c.words, _all(own) | c.says, c.verb, c.doubt, c.body) for c in clauses)
            if not bullet and not label and _DATED.search(text) and "," in text and not any(_is_verb(w.raw) for c in clauses for w in c.words):
                header = _parts(text) if work else ()
            # "DevOps Engineer at CloudCo. Migrated ...": the first part says where
            around = (header if bullet else ()) + tuple(p for c in clauses if not c.verb and len(clauses) > 1 and not label for p in _parts(c.text))
            out.append(_Line(text, f" {_norm(text)} ", label, value, clauses, around, kind,
                             frozenset(_norm(t) for t in (text, value, *re.split(r"(?<=[.!?])\s+", value)))))
            if skills and label and kind in ("prose", "value") and not asked:
                out += [_Line(text, f" {_norm(text)} ", name, says, _clauses(says, what == "list"), around, what, frozenset((_norm(says),)) if what == "prose" else frozenset())
                        for what, name, says in _evidence(label, value)]
    return tuple(out)


def _quoted(quote: str, data: str) -> list[_Line]:
    """The whole lines a quote was copied from; [] when one part of it is not in the profile word for word."""
    lines, parts, out = _profile(data), [], []
    for piece in str(quote or "").split("\n"):
        if whole := [x for x in lines if x.plain.strip() and x.plain == f" {_norm(piece)} "]:
            out += [x for x in whole if x not in out]
        elif asked := re.search(r"Q: .+? \| A: ", piece):  # a saved question with its answer is one line
            parts.append(_norm(piece[asked.start():]))
        else:
            parts += [p for p in (_norm(p) for p in re.split(r"\.{3,}|\u2026|\s\|\s", piece)) if p]
    for part in parts:
        hits = [x for x in lines if f" {part} " in x.plain]
        if not hits or not re.search(r"[a-z]", part):
            return []
        out += [x for x in hits if x not in out]
    return out


# ------------------------------------------------------------------------------------------------ the question
_SUPERLATIVE = frozenset(_stem(w) for w in "most best main primary primarily mainly strongest favourite favorite preferred".split())
_HELD = frozenset(_stem(w) for w in "certification licence degree diploma visa permit clearance award patent publication membership qualification".split())
_MODAL = re.compile(r"\b(?:willing|able|unable|comfortable|open to|ready|prepared|available|happy to|okay|interested|agree|plan|intend|want|prefer|like to|can|could|would|will|should|may)\b", re.I)
_NARRATIVE = re.compile(
    r"^(?:please |kindly )?(?:(?:can|could|would|will) you (?:please )?)?(?:briefly )?(?:describe|explain|outline|summari[sz]e|tell|share|elaborate|discuss|introduce|walk|"
    r"list|give (?:us |me )?(?:an? )?(?:brief )?(?:example|overview|summary|description)|write (?:about|a (?:short|brief|cover))|why\b|how (?:do|did|have|would|will|are|can) you\b|"
    r"what (?:is|was|are) your (?:\w+ )*(?:experience|approach|process|background|style)\b|what (?:do|did|would|have) you (?:do|done|enjoy|like|bring)\b|"
    r"what (?:interests|excites|attracts|drives) you\b|what makes you\b|cover letter\b|about (?:you|me|yourself)\b)", re.I)
# Words that say how to answer, not about what.
_META = frozenset("""describe explain outline summarise summarize tell share give example overview summary walk through briefly brief time situation when
project projects work worked role job challenge challenges problem problems solve solved professional practical own level competence yourself about us we our proud part one two
three four want join apply applying interest interests interested position company here background why should hire how approach process style detail details more most best great good complex difficult list any what handle current real had""".split())
_WHY = re.compile(r"\bwhy\b|\b(?:interests|attracts|excites|draws) you\b|\bcover letter\b", re.I)
_VAGUE = frozenset(_stem(w) for w in "service system application production technical software tool technology thing team large scale environment good run build".split())  # "services you run at home" is about the home
_MANY = re.compile(r"\b(?:how many|how much|number of|no\.? of|total number of)\s+(.+)", re.I)
_WHICH = re.compile(r"(?:(?:in|for|with|on) )?(?:which|what)(?: (?:of )?(?:these|the following|the|those))?(?: (?P<kind>.*?))?\s*\b(?P<rest>(?:do|does|did|have|has|had|are|is|was|were|best|describes?|would|will|can)\b.*)", re.I)
_CLASSES = (  # what a form calls a kind of tool -> the tools of that kind
    (r"\bcloud\b", "aws azure gcp oci oracle_cloud ibm_cloud digitalocean heroku"),
    (r"\bbuild (?:server|tool|system)|\bci\b|\bcicd\b|\bcontinuous (?:integration|delivery|deployment)|\bpipeline tool", "jenkins gitlab_ci github_actions circleci travis_ci teamcity bamboo tekton spinnaker azure_devops"),
    (r"\bmonitoring|\bobservability|\balerting", "prometheus grafana datadog splunk new_relic dynatrace appdynamics nagios zabbix elk cloudwatch"),
    (r"\bconfiguration management", "ansible puppet chef saltstack"),
    (r"\binfrastructure as code|\biac\b|\bprovisioning", "terraform opentofu terragrunt pulumi cloudformation bicep crossplane"),
    (r"\borchestrat", "kubernetes openshift nomad ecs eks aks gke rancher"), (r"\bcontainer (?:runtime|engine|tool)", "docker podman containerd"),
    (r"\bdatabases?\b", "mysql mariadb postgresql mssql sql_server oracle sqlite mongodb cassandra redis dynamodb cosmos_db neo4j couchbase db2 snowflake bigquery redshift"),
    (r"\b(?:programming|scripting|coding) languages?", "java javascript typescript python ruby rust go golang scala kotlin swift perl php bash powershell groovy julia matlab r c c++ c# cobol lua dart"),
    (r"\boperating systems?", "linux unix ubuntu debian centos rhel red_hat windows windows_server macos"), (r"\bversion control|\bsource control", "git svn"),
)
_KINDS = (*_CLASSES,  # the same for telling what a question or a text is about
    (r"\b(?:web|python|back[- ]?end) frameworks?", "fastapi django flask"), (r"\b(?:workflow|data|pipeline)? ?orchestrat|\bschedul|\bworkflow", "airflow luigi prefect dagster argo_workflows"),
    (r"\bstreaming|\bmessag\w+|\bevent", "kafka flink rabbitmq kinesis pulsar nats"), (r"\b(?:bi|visuali[sz]ation|dashboard|reporting)\b", "tableau power_bi looker grafana excel"),
    (r"\btest\w*\b", "pytest junit selenium cypress playwright tox jest"), (r"\bfront[- ]?end frameworks?|\bjavascript frameworks?", "react angular vue svelte"), (r"\binfrastructure (?:\w+ )?(?:as|in|through) code|\bprovision", "terraform opentofu terragrunt pulumi cloudformation bicep crossplane ansible"),
    (r"\bcontaineri?[sz]?\w*", "docker podman containerd kubernetes eks aks gke openshift"), (r"\bscript", "bash python powershell perl groovy"),
    (r"\bdatabases?\b|\bsql\b", "postgresql mysql mariadb oracle mongodb redis"), (r"\bdocument", "runbook guide manual wiki playbook"),
    (r"\b(?:release|deploy\w*)\b", "ci_cd pipelin deploy jenkins gitlab_ci github_actions"), (r"\b(?:junior|colleagues?|people|mentor\w*)\b", "junior peopl train mentor team"),
    (r"\bsite reliability(?: engineering)?|\bsre\b", "kubernetes prometheus grafana monitor incident alert uptime"),
    (r"\b(?:skills?|technolog\w+|tech stack)\b", " ".join(_NAME_TOKENS)), (r"\bstrengths?\b", "strong"), (r"\bbackground\b", " ".join(_NAME_TOKENS)),
)
_CLOUD_WORDS = frozenset("aws azure gcp oci eks aks gke ec2 s3 rds vpc iam lambda ecs fargate cloudformation cloudwatch".split())
_NO_CHOICE = re.compile(r"^(?:none|neither|all of|any of|other|others|n/?a|not applicable|not sure|unsure|don.?t know|prefer not|decline|i (?:do not|don.?t))\b", re.I)


# "(or similar tools)", "(EKS preferred)": more than what is asked for, not a part of it.
_OPTIONAL = re.compile(r"\s*\(\s*(?:or|and)?\s*(?:any )?(?:similar|equivalent|comparable)\b[^()]*\)|\s*\([^()]*\b(?:preferred|a plus|nice to have)\s*\)|,?\s+(?:or|and) (?:any )?(?:similar|equivalent|comparable)\b(?: (?:tools?|technolog(?:y|ies)|platforms?|frameworks?|services?|languages?))?(?=\s*(?:[).?*:]|$))", re.I)
# A requirement written as a sentence: "Hands-on experience with Terraform and Ansible."
_REQUIREMENT = re.compile(r"(?:(?:hands[- ]on|practical|working|proven|good|solid|strong|prior|professional|demonstrated|previous) )*(?:experience|knowledge|understanding|familiarity|proficiency)\s+(?:with|in|of|using)\b[^?:]*\.\s*\*?$"
                          r"|(?:(?:hands[- ]on|practical|working|proven|good|solid|strong|prior|professional|demonstrated|previous|extensive|deep|in[- ]depth|excellent|sound) )+(?:experience|knowledge|understanding|familiarity|proficiency)\s+(?:with|in|of|using)\b[^?:.]*$", re.I)
# "Do you have experience with A? We need this for ...": why they ask, no part of the question.
_REASON = re.compile(r"(?<=\?)\s+(?:we|our \w+) (?:need|use|ask|require)s? (?:for )?(?:this|it|that)\b(?! to\b)[^?.]*\.?\s*\*?$", re.I)


# "Do you have experience with any programming language? If yes, which one?" in one box
_ANY_WHICH = re.compile(r"do you have (?:any |some )?(?:hands[- ]on |practical |prior |working )?(?:experience|knowledge) (?:with|in|of) any (?:of the )?((?:\w+ ){0,2}?(?:language|tool|framework|database|platform))s?\s*\? "
                        r"*if (?:yes|so),? (?:please )?(?:which|what|specify|mention|name|list|state)\b[^?.]*[?.]?", re.I)


class _Question(NamedTuple):
    form: str             # yesno | number | choice | value | prose
    text: str             # the positive reading
    turned: bool          # the question is asked the other way round
    words: tuple
    need: frozenset       # what the line has to say
    noun: tuple           # number: what is counted
    kind: str             # "Which build server ...": build server


# "How many people manage you?": somebody does something to him, so a line about his own deeds answers another question.
_TO_HIM = re.compile(r"(?:how many|who|which|does|do(?! you)|did(?! you)|has|have(?! you)|is|are(?! you)|was|were(?! you))\b(?!.*\b(?:do|did|have|are|were|can|could|will|would) you\b).*"
                     r"\b(?!(?:to|with|for|by|about|like|than|do|did|have|are|were|can|could|will|would|of|from|on|in|at|under)\b)[a-z]+ you\W*", re.I)


@lru_cache(maxsize=1024)
def _question(a, options) -> _Question | None:
    text = re.sub(r"\s+", " ", re.sub(r"\((?:required|optional|mandatory|yes ?/ ?no)\)", " ", _REASON.sub("", qm.clean(a.english)), flags=re.I)).strip(" *:")
    if _TO_HIM.fullmatch(text):
        return None
    text, which_one = _ANY_WHICH.subn(r"Which \1 have you used?", text) if not options else (text, 0)
    turned = False
    texts = {qm._fold(o) for o in options or ()}
    text = _OPTIONAL.sub("", re.sub(r",\s*([^,()]+?)\s+or (?=(?:similar|equivalent|comparable)\b)", r" or \1 or ", text, flags=re.I)).strip()  # "A, B or similar": any of them
    yes_no = bool(options) and bool(texts & {"yes", "true"} or any(t.startswith("yes ") for t in texts)) and any(re.match(r"no\b|false\b", t) for t in texts)
    if yes_no or not options and not which_one and (a.wants == "yesno" or _REQUIREMENT.match(qm.clean(a.english))) and not _NARRATIVE.match(text):
        positive, count = qm._positive(qm._plain(text))
        if a.negated is None or count > 1 or bool(count) != bool(a.negated):
            return None
        if count:  # the plain form is in small letters, so names are read from the question as it was asked
            turned, text = True, " ".join(w for w in re.sub(r"(?i)n't\b", " not", text).split() if w.lower().strip("?,.") not in ("not", "never")) \
                if re.search(r"(?i)\b(?:not|never)\b|n't\b", text) else positive
        words = _lex(re.sub(r"\s*\b(?:before|previously|at work)\W*$", "", text, flags=re.I))
        return _Question("yesno", text, turned, words, _hard(words), (), "")
    if many := _MANY.search(text):
        head = re.split(r"\b(?:do|does|did|have|has|had|are|is|was|were|can|will|would|you|in|with|for|on|at|to|report|reports)\b", many[1], maxsplit=1, flags=re.I)
        noun = tuple(w.stem for w in _lex(head[0]) if w.stem not in _STOP_STEMS and w.stem not in _GENERIC_STEMS)
        words = _lex(text)
        need = _hard(words) - {"many", "much", "number", "how", "no"}
        return _Question("number", text, False, words, need, noun, "") if noun or "experienc" in _all(words) else None
    words = _lex(text)
    if options:
        which = _WHICH.match(text)
        kind = which["kind"] or "" if which else ""
        need = _meaning(which["rest"]) if which else _hard(words)
        need |= _meaning(kind) & _HELD | _meaning(kind) & {"our", "we"}
        return _Question("choice", text, False, words, need, (), kind if which else "")
    if _NARRATIVE.match(text):
        return _Question("prose", text, False, words, _hard([w for w in words if w.raw.lower() not in _META]), (), "")
    which = _WHICH.match(text)
    return _Question("value", text, False, words, _hard(words) - {"name"}, (), (which["kind"] or "") if which else "")


# ------------------------------------------------------------------------------------------------ who did what to what
_LINK = frozenset("""to from for with in on at by about regarding concerning via using that which who whom whose where when while during across through into onto over under after before
because so as per within without against between among next near behind instead including like than until since towards toward inside outside around upon off end""".split())
_NOT_THE_SAME = frozenset("off about regarding concerning like than instead against near next behind outside around before after until without that which who whom whose where".split())  # "Reports about Terraform"
_CONTAINER = frozenset(_stem(w) for w in "team group number set range variety fleet series pool suite collection crew squad couple dozen hundred thousand lot majority batch".split())
_BE = frozenset("was were been being be is are got".split())
_HIMSELF = frozenset("""i we have has had also then later and am personally responsible accountable for in charge of the a an currently recently now often jointly first who
year years month months to on by january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec""".split())
_COLLECTIVE = frozenset(_stem(w) for w in "team company customer client manager colleague group vendor supplier consultant partner department people".split())
_NOUN_TOO = frozenset("reports tests plans designs builds supports releases scales works uses runs leads".split()) - {"uses", "runs", "leads", "works"}
# Doing one of these to a thing, or with it, is using it. Reading, comparing, recommending or avoiding it is not.
_USES = (_VERB_STEMS - {_stem(w) for w in "sell speak help support plan train mentor choose find hold keep give take bring win teach begin own".split()}) | _GENERIC_STEMS | {_stem(w) for w in """
    containerize containerise dockerize dockerise package orchestrate provision host query code program script debug tune optimize optimise upgrade patch schedule instrument refactor convert port rewrite launch ship
    deliver establish introduce adopt standardize standardise prototype engineer modernize modernise harden restore process publish connect handle operate oversee setup extend expose model render index back
    backup rebuild replicate customize customise enable enhance integrate parse stream store load collect visualize visualise""".split()}
_TELLS = frozenset(_stem(w) for w in "teach explain present show".split())  # "I taught Python to 15 students": he taught 15 students
_HOLDS = frozenset(_stem(w) for w in "hold earn obtain pass achieve complete receive get gain win acquire renew issue award certify grant".split())
_SCHOOL = re.compile(r"\bmy (?:very )?first\b|\b(?:universit\w+|college|school|course\w*|hackathon|hobby|thesis|semester|student|personal project|side project|tutorial|bootcamp)\b", re.I)
_EMPLOYED = re.compile(r"\b(?:work|worked|working|employed) (?:at|for)\b", re.I)
_IN_A_PLACE = re.compile(r"\b(?:work|worked|working|employed) (?:in|inside|within) (?:an?|the)\b", re.I)


_NOT_THE_VERB = frozenset("have has had am was do did can could will would should may might must never not also then only still often always sometimes usually mostly mainly currently now later first both i".split())


def _verb_at(words: tuple, i: int) -> bool:
    low = words[i].raw.lower()
    if i == 1 and words[0].raw == "I" and low not in _NOT_THE_VERB and not low.endswith("ly"):
        return True  # "I file the tax returns": whatever stands behind "I" is what he does
    if low == "setup" and i and "," not in words[i - 1].sep and not words[i - 1].raw.lower().endswith("ly") and words[i - 1].raw.lower() not in _NOT_THE_VERB | {"and", "then", "to", "you", "we", "ever"}:
        return False  # "the EKS setup" is a thing
    if i and not _is_verb(low) and not low.endswith("ing") and words[i + 1:i + 2] and words[i + 1].stem == _GROUP_OF["peopl"] and words[i - 1].raw.lower() not in ("to", "you", "i", "and", "or", "also"):
        return False  # "trained 6 support engineers": support is what they are, not what he did
    return _does_first(words, i) or low.endswith("ing") and words[i].stem in _VERB_STEMS and (words[i].raw.islower() or not i)


@lru_cache(maxsize=16384)
def _first_verb(words: tuple) -> int | None:
    return next((i for i in range(len(words)) if _verb_at(words, i)), None)


@lru_cache(maxsize=16384)
def _somebody_else(words: tuple) -> bool:
    """"Bluebird Systems used Java", "Team built a cluster": a name or a noun stands where only "I" may stand."""
    v = _first_verb(words)
    if not v:
        return False
    low = words[v].raw.lower()
    if words[v - 1].raw.lower() == "to":
        return True   # "Able to lead a team"
    if not (_is_verb(low) or low.endswith("ing") or low.endswith("s") and low not in _NOUN_TOO):
        return False  # "Strong design skills": no verb at all
    if low.endswith("ing") and words[0].raw.lower() in ("my", "i") and any(w.raw.lower() in ("is", "are") for w in words[1:v - 1]):
        return False  # "My main strength is calm incident handling"
    before = list(words[:v])
    cut = max((i for i, w in enumerate(before) if re.search(r"[:|)]|\s[-\u2013\u2014]\s", w.sep)), default=-1)
    before = before[cut + 1:]
    if before and before[0].raw.lower() in ("as", "at", "in", "during", "since", "from", "on", "while", "with", "for", "through", "within", "after", "before"):  # "At CloudCo, I built ..."
        comma = max((i for i, w in enumerate(before) if "," in w.sep), default=None)
        before = before[comma + 1:] if comma is not None else [w for w in before if w.stem in _COLLECTIVE]
    return any(w.raw.lower() not in _HIMSELF | _BE and not w.raw.lower().endswith("ly") and not w.stem.startswith("#") for w in before)


@lru_cache(maxsize=16384)
def _roles(words: tuple, v: int) -> tuple:
    """What follows a verb: ((None, words) for what it is done to, ("to", words) for what comes after a small word)."""
    out, now, where = [], [], None

    def close():
        if now:
            out.append((where, tuple(now)))
            now.clear()
    for k in range(v + 1, len(words)):
        w, low = words[k], words[k].raw.lower()
        if low in ("every", "each", "per", "once", "twice") and now:  # "I reconcile 8 accounts every week": the week is not what he reconciles
            close()
            where = "when"
        elif low == "of":
            inside = bool(now) and words[now[-1]].stem in _CONTAINER
            close()
            where = where if inside else "of"
        elif low in _LINK or low.endswith("ing") and w.raw.islower() and w.stem in _VERB_STEMS and now:
            close()
            where = low if low in _LINK else "doing"
        else:
            if low in ("and", "or", "plus") or k > v + 1 and re.search(r"[,;(]", words[k - 1].sep):
                close()
            if low not in ("and", "or", "plus") and not low.endswith("ly") and (w.stem not in _STOP_STEMS or w.stem.startswith("#")):
                now.append(k)
    close()
    return tuple(out)


def _head(words: tuple, phrase: tuple):
    return next((words[i] for i in reversed(phrase) if not words[i].stem.startswith("#")), None)


def _passive(words: tuple, j: int) -> bool:
    return any(w.raw.lower() in _BE for w in words[max(0, j - 2):j]) and not words[j].raw.lower().endswith("ing")


def _his_deed(words: tuple, v: int, j: int) -> bool:
    """The verb at j is something he did: the first verb, one beside it, or the purpose of it. "Offered to lead" is not leading."""
    if j == v:
        return True
    before, low = words[j - 1], words[j].raw.lower()
    if low.endswith("ing"):
        return "," in before.sep or before.raw.lower() in ("by", "and", "while", "when")
    if before.raw.lower() in ("and", "then", "also", "or") or "," in before.sep:
        return True
    if before.raw.lower() == "to" and not _is_verb(low):
        objects = [_head(words, p) for where, p in _roles(words[:j - 1], v) if where is None]
        return words[v].stem in _USES and bool(objects) and not any(o and o.stem in _COLLECTIVE for o in objects)
    return False


def _deeds(target: str, words: tuple) -> list[int]:
    v = _first_verb(words)
    return [] if v is None else [j for j in range(v, len(words)) if words[j].stem == target and _verb_at(words, j) and _his_deed(words, v, j)]


def _elsewhere(words: tuple, phrase: tuple, head: str, need: frozenset, body: tuple, there: tuple) -> bool:
    """"Linux servers" is not in "Windows servers and Linux laptops": the word stands, but in front of another thing."""
    for i in phrase:
        word = words[i].stem
        if word == head or word not in need:
            continue
        homes = [p for _, p in there if any(word in (body[k].stem, *body[k].also) for k in p)]
        if homes and not any(word in ((last := _head(body, p)).stem, *last.also) or head in {s for k in p for s in (body[k].stem, *body[k].also)} for p in homes if _head(body, p)):
            return True
    return False


def _asked_verb(words: tuple, need: frozenset) -> int | None:
    return next((i for i in range(len(words)) if words[i].stem in need and _verb_at(words, i)), None)


def _fits(words: tuple, need: frozenset, clause: _Clause, obj: str = "") -> bool:
    """The clause tells the same deed as these words: done by him, in the same direction, to the same thing. All words of `need`
    are known to be in it. obj: a choice or value that takes the place of the thing asked for ("Which of these have you managed?")."""
    body = clause.body
    if need & _HELD and not _holds(need, clause):
        return False
    v = _first_verb(body)
    if v is None:
        return True   # a title, a certificate, a list
    if _somebody_else(body):
        return False
    q = _asked_verb(words, need)
    if q is None:
        return True
    for j in _deeds(words[q].stem, body):
        there = _roles(body, j)
        direct = {s for where, p in there if where is None and (h := _head(body, p)) for s in (h.stem, *h.also)}
        if _passive(words, q):
            if not _passive(body, j) and direct:
                continue  # "Promoted 3 engineers" is not being promoted
        elif _passive(body, j):
            continue
        if obj and direct and obj not in direct:
            continue
        for where, phrase in _roles(words, q):
            h = _head(words, phrase)
            if h is None or h.stem not in need or where is not None and h.stem not in clause.says:
                continue   # the employer may stand in the line above
            if where is None and h.stem not in direct or _elsewhere(words, phrase, h.stem, need, body, there):
                break
            if where is not None and not any(h.stem in {body[i].stem for i in p} | {s for i in p for s in body[i].also} and (at == where or at not in _NOT_THE_SAME) for at, p in there):
                break
            if where in ("in", "within", "inside") and _their_place(body, h.stem, there):
                break
            if _unfinished(words, q, body, j):
                break
        else:
            return True
    return False


_THEY = _COLLECTIVE - {_stem("company"), _stem("department")} | {_GROUP_OF["peopl"], _stem("user"), _stem("student")}


def _their_place(body: tuple, place: str, there: tuple) -> bool:
    """"I worked with customers in Japan": where the customers are, he may never have been."""
    return any(place in {body[i].stem for i in p} and k and there[k - 1][0] in ("with", "for", "to") and (h := _head(body, there[k - 1][1])) and h.stem in _THEY
               for k, (_, p) in enumerate(there))


_MADE = frozenset(_stem(w) for w in "write build create develop implement migrate design deliver complete finish establish launch introduce publish translate compose release obtain earn".split())


def _unfinished(words: tuple, q: int, body: tuple, j: int) -> bool:
    """"I am writing a book" is no "Yes, I have written one"."""
    return (body[j].stem in _MADE and body[j].raw.lower().endswith("ing") and j and body[j - 1].raw.lower() in ("am", "are", "is", "still", "currently", "now")
            and not words[q].raw.lower().endswith("ing") and any(w.raw.lower() in ("have", "has", "did") for w in words[:q]))


def _holds(need: frozenset, clause: _Clause) -> bool:
    """A certificate is his when he holds or got it, not when he hired people who have one or built a page about it."""
    body = clause.body
    if need & _NAME_TOKENS - _all(_itself(clause.words)):
        return False  # a certificate for EKS is none for Kubernetes
    if any(w.stem == _GROUP_OF["peopl"] and w.stem not in need for w in body):
        return False
    v = _first_verb(body)
    if v is not None and any(at is not None and any(body[i].stem in need & _HELD for i in p) for at, p in _roles(body, v)):
        return False   # "Completed half of the certification", "Passed on a certification"
    return not _somebody_else(body) and all(w.stem in _HOLDS or w.stem in _HELD for i, w in enumerate(body) if _verb_at(body, i))


def _in_use(need: frozenset, clause: _Clause, words: tuple = ()) -> bool:
    """The clause tells that he worked with these things."""
    body = clause.body
    v = _first_verb(body)
    if v is None or _somebody_else(body) or _passive(body, v) or body[v].stem not in _USES:
        return False
    there = _roles(body, v)
    if any(_their_place(body, s, there) for s in need):
        return False
    employed = body[v].stem in _GENERIC_STEMS or body[v].stem in _HOLDS
    place = next((k for k, (at, p) in enumerate(there) if at in ("in", "on") and not {body[i].stem for i in p} & (_NAME_TOKENS | need)), len(there))
    if employed and any(need & {body[i].stem for i in p} for _, p in there[place + 1:]) and not need & _NAME_TOKENS and not any(need & {body[i].stem for i in p} for _, p in there[:place]):
        return False   # "Worked in a building with customers"
    directly = {body[i].stem for at, p in there if at is None for i in p}
    for at, phrase in there:
        if at == "for" and body[v].stem == "use" and need & directly:
            continue  # "used Terraform for the VPC": what it was used for, no employer
        if need & {body[i].stem for i in phrase} and (at in _NOT_THE_SAME or {body[i].stem for i in phrase} & _NAME_TOKENS & need and at in (("at", "for") if employed else ("at",))):
            return False   # "Worked at Oracle" says nothing about its database
        if at == "for" and not employed and need & {body[i].stem for i in phrase} and not need & _NAME_TOKENS:
            return False   # "Resolved tickets for a billing platform": whom it was done for, not what he worked with
    if not need & _NAME_TOKENS and _IN_A_PLACE.search(" ".join(w.raw for w in words)):  # "bank reconciliation" is no work in a bank
        return employed and any(at in ("at", "for", "in", "inside", "within") and (h := _head(body, p)) and h.stem in need for at, p in there)
    if _EMPLOYED.search(" ".join(w.raw for w in words)):
        return employed and any(at in ("at", "for") and need & {body[i].stem for i in phrase} for at, phrase in there)
    return True


def _asks_today(q_text: str, words: tuple, need: frozenset) -> bool:
    """"Do you lead a team?", "Do you work from home?": what he did once is no answer. "Do you work with Docker?" is one about experience."""
    return bool(re.match(r"\W*(?:do|are) you\b", q_text, re.I)) and (_asked_verb(words, need) is not None or bool(re.search(r"\byou (?:\w+ )?work(?:ing)? (?!with\b|on\b|as\b)", q_text, re.I)))


_HOLDING = re.compile(r"\W*do you (?:\w+ )?(?:have|own|hold|possess)\b(?! (?:\w+ )*experience)", re.I)


def _had(line: _Line) -> bool:
    """"I had a company phone at my last job": he has none that we know of."""
    return any(re.search(r"\b(?:had|owned|used to (?:have|own))\b(?! to\b)", c.text, re.I) and not re.search(r"\b(?:have|has) had\b", c.text, re.I) for c in line.clauses)


def _is_now(line: _Line, need: frozenset = frozenset()) -> bool:
    """It is told as something he does today: "Leading a team", or any line under the job that runs to the present."""
    around = frozenset().union(*line.around)
    if any(re.fullmatch(r"#(?:19|20)\d\d", w) for w in around) or "present" in around:
        return "present" in around
    about = [c for c in line.clauses if need & c.says] or line.clauses  # "I passed the first part. I am no chartered accountant yet."
    past = any(_is_verb(c.body[v].raw) and not any(w.raw.lower() in ("am", "are", "is") for w in c.body[max(0, v - 3):v]) for c in about if (v := _first_verb(c.body)) is not None)
    if line.label:  # "Work from home: Yes" holds today, "Note on work: I worked from home in 2021" does not
        return line.kind != "prose" or not past or bool(re.search(r"\b(?:have|has) .*\bsince\b|\b(?:currently|today|at present)\b", line.value, re.I))
    return not past


# ------------------------------------------------------------------------------------------------ what a line says
_OF_OTHERS = re.compile(r"(?:my|our|the) (?:\w+ )?(?:team|manager|company|employer|firm|colleagues?|group|lead|clients?|customers?|owner|landlord)\b|(?:our|his|her|their) (?!\w+ (?:is|are|was|were)\b)[a-z]+ (?:[a-z]+ )?[a-z]+(?:s|ed) \w"
                        r"|my [a-z]+ (?!(?:always|this|has been)\b)[a-z]+[^s\W]s (?!(?:is|are|was|were|include|for|with|of|in|at|and|to)\b)\w", re.I)
_HE_DID = re.compile(r"i (?:\w+ly )?(?!was\b|were\b|am\b|got\b|have been\b|had been\b)[a-z]+ed\b", re.I)  # "I wired cabinets by circuit diagrams": how, not who
_BEFORE_HIM = re.compile(r"\b(?:before|until|after) i (?:joined|came|started|arrived|was hired|left)\b", re.I)  # "We moved from SAP to Odoo before I joined"


def _weak(clause: _Clause, allowed: frozenset) -> bool:
    told = clause.text.partition(": ")[2] if clause.topic else clause.text
    return clause.doubt or bool(((clause.says | clause.topic - {"not"}) & _WEAK) - allowed) or bool(_OF_OTHERS.match(told) or _BEFORE_HIM.search(told)) or any(
        two.raw.lower() == "by" and one.stem in allowed and not _HE_DID.match(told) and not (three.stem.startswith("#") or three.raw.lower().endswith("ing"))
        for one, two, three in zip(clause.words, clause.words[1:], clause.words[2:]))  # "a team led by a colleague", not "costs cut by 20%"


_NARROWS = re.compile(r"\b(?:jobs?|projects?|roles?|positions?|compan(?:y|ies)|employers?|teams?|schools?|universit\w+|college|courses?|years?|months?|current|last|first|previous|past|now|today|at|in|with|for|during|before|since)\b|\d", re.I)
_SO_FAR = frozenset(_stem(w) for w in "yet ever far before personally myself".split())


def _denies(need: frozenset, clause: _Clause, label: str) -> bool:
    """"I have not used AWS, Azure or Google Cloud yet" denies each of the three. A denial that is limited by anything ("in
    production", "alone", "Job 2:") denies only that much, so it is no No."""
    free = need | {_stem(w) for w in _NEGATIVE} | _NEGATIVE | {"#0"} | _SO_FAR
    named = re.fullmatch(r"(?:a )?(?:note|remark) (?:on|about) (.+)", label, re.I)
    extra = _hard(clause.body if named and not _NARROWS.search(named[1]) else _lex(label) + clause.body) - free
    if extra and (v := _first_verb(clause.body)) is not None:
        there = _roles(clause.body, v)
        things = [frozenset(clause.body[i].stem for i in p) - free | need & {clause.body[i].stem for i in p} for where, p in there if where is None]
        if len(things) > 1 and need in things and re.search(r"\b(?:or|nor)\b", clause.text, re.I) and extra <= frozenset().union(*things):
            extra = frozenset()  # the others stand beside it in the same list
    return not extra and not _weak(clause, need | {_stem("without")})


def _negatives(clause: _Clause) -> bool:
    return any(w.raw.lower() in _NEGATIVE for w in clause.words)


def _ways(words) -> set:
    """(from | to, what): moving from one thing to another is not the same the other way round."""
    out = set()
    for i, w in enumerate(words):
        if w.raw.lower() in ("from", "to"):
            after = next((x for x in words[i + 1:i + 4] if x.stem not in _STOP_STEMS and not x.stem.startswith("#")), None)
            out.update((w.raw.lower(), s) for s in ((after.stem, *_IMPLIES.get(after.stem, ())) if after else ("",)))
            if words[i + 1:i + 2] and words[i + 1].stem.startswith("#"):
                out.add((w.raw.lower(), words[i + 1].stem))  # "from 6 hours to 2 hours"
    return out


def _same_counts(words, clause: _Clause) -> bool:
    """"12 clusters" is not said by "clusters for 12 services"."""
    there = _pairs(clause.words)
    return all(n in there or not n[1] and n[0] in {m[0] for m in there} for n in _pairs(words))


def _turned_round(words, clause: _Clause) -> bool:
    mine, theirs = _ways(words), _ways(clause.words)
    return any(({"from": "to", "to": "from"}[way], what) in theirs and (way, what) not in theirs for way, what in mine)


def _part_of_longer_name(need: frozenset, clause: _Clause) -> bool:
    """"AWS Glue" is not AWS: a tool followed by one more name that nobody asked about is another product."""
    if need & _HELD:
        return False  # "Certified Kubernetes Administrator" is asked for as a whole
    for one, two in zip(clause.words, clause.words[1:]):
        if one.stem in need and one.stem in _NAME_TOKENS and two.raw[:1].isupper() and two.stem not in need and f"{one.raw} {two.raw}" in clause.text:
            return True
    return False


def _is_used(name: str, line: _Line) -> bool | None:
    """Has he used this one thing, according to this line? None: it does not say."""
    return _states(frozenset((name,)), True, (), line)


_CERTIFICATE = re.compile(r"(?:certificat\w*|certified|licen[cs]e)", re.I)
_CERTIFICATE_LINE = re.compile(r"(?:certificat\w*|certification) ?(\d*)(?: (?:name|title))?", re.I)
_NOT_HELD = re.compile(r"\b(?:planned|in progress|ongoing|preparing|expired|lapsed|pending|foundation|not (?:yet )?(?:passed|completed)|failed|training|course|level)\b", re.I)


def _certificate(need: frozenset, words, line: _Line) -> bool:
    """"Certificate 1 name: Certified Kubernetes Administrator (CKA)" is the Yes to "Do you have the CKA certificate?": the whole
    name, and nothing about it being planned or expired."""
    if line.kind == "duration" or not _CERTIFICATE_LINE.fullmatch(line.label.strip()) or not _CERTIFICATE.search(" ".join(w.raw for w in words)) or _NOT_HELD.search(line.value):
        return False
    certain = {w.stem for w in _lex("certificate certificates certified certification work a at in the of")}
    asked = need - certain
    names = [re.sub(r"\([^)]*\)", " ", line.value), *re.findall(r"\(([^)]*)\)", line.value)]
    return bool(asked) and any(asked == _hard(_lex(n, True)) - certain or asked == _hard(_lex(n)) - certain for n in names)


def _states(need: frozenset, general: bool, words, line: _Line) -> bool | None:
    """True / False when the line says that / says that not, None when it does not say. general: the question only asks for use."""
    if not need:
        return None
    if line.label and _certificate(need, words, line):
        return True
    if line.label:
        own = _meaning(line.label, line.kind == "duration")
        if line.kind == "flag":
            turned = qm.negated(line.label)
            if own != need or turned is None or not own:
                return None
            return (line.value[:1].lower() in "yt") != turned
        if line.kind == "duration":
            m = _AMOUNT.fullmatch(line.value)
            if own != need and not (len(own) == 1 and float(m[1]) > 0 and need <= set(_IMPLIES.get(next(iter(own)), ()))):
                return None
            return float(m[1]) > 0 if general and m[2] and m[2][0].lower() in "ymwd" else None
        if line.kind == "list":
            items = [i for i in (_meaning(x.strip(" ."), True) for x in _listed(line.value)) if i]
            items += [frozenset((s,)) for i in items if len(i) == 1 for s in _IMPLIES.get(next(iter(i)), ())]
            return True if general and need <= frozenset().union(*(i for i in items if i <= need)) else None
        if line.kind == "value":
            return None
    for clause in line.clauses:
        says = clause.says
        if clause.topic and _negatives(clause) and any(w.raw.lower() in ("it", "one", "them", "this", "that") for w in clause.body):
            says |= clause.topic  # "Note on Java: ... I have never used it": a No may point back to the topic, a Yes never does
        if not need <= says or not need & says or _turned_round(words, clause) or not _same_counts(words, clause):
            continue
        if _negatives(clause) and not clause.doubt:
            if _denies(need, clause, line.label):
                return False
            continue
        if _weak(clause, need) or general and not _in_use(need, clause, words) or _part_of_longer_name(need, clause) or not _fits(words, need, clause):
            continue
        return True
    return None


# ------------------------------------------------------------------------------------------------ several things at once
_BETWEEN = re.compile(r"\s*,\s*(?:(?:and/or|and|or|&)\s+)?|\s+(?:and/or|and|or|&)\s+|/", re.I)
_EXAMPLE = re.compile(r"(?<![\w+#./-])(?P<kind>(?:(?!(?:with|in|on|using|of|for|to|and|or|by|about|including|like|such)\b)[\w+#./-]+\s+){0,4})(?:such as|like|e\.?g\.?,?|including|for example)\s+", re.I)


def _stems(words: str) -> frozenset:
    return frozenset(_stem(w) for w in words.split())


_ANY_KIND = _stems("tool technology platform framework service language system software solution product environment thing")
_BACKEND = re.compile(r"\b(back[- ]?end|server[- ]side) (applications?|apps?|services?|systems?|software|apis?)\b", re.I)
_EASY = "hand understanding practical proficient skill experienced good solid proven working prior professional familiar comfortable demonstrated both"  # said of any real use
# What a form puts behind a name without asking for more: "AWS cloud services", "CI/CD pipeline implementation".
_FILLER, _FILLER_CI = _stems("cloud infrastructure service platform environment technology tool system"), _stems("pipeline implementation workflow tool")
_CLOUDS = frozenset("aws azure gcp oci".split())
_SYSTEMS = re.compile(r"\b(linux|unix|windows|ubuntu|debian|centos) (?:systems?|environments?)\b", re.I)


# What a tool is there for: who has used Bash has done scripting. Only for questions about experience with the tool itself.
_MADE_FOR = {**dict.fromkeys(("prometheus", "grafana", "datadog", "new_relic", "dynatrace", "nagios", "zabbix"), _stems("monitor monitoring tool")),
             **dict.fromkeys(("bash", "powershell"), _stems("script scripting language tool")), **dict.fromkeys(("fastapi", "django"), _stems("develop build backend application api web framework python")),
             **dict.fromkeys(("terraform", "opentofu", "pulumi", "cloudformation"), _stems("infrastructure code iac provisioning tool") | {"iac"})}


def _filler(words: tuple) -> set:
    out, kept, run = set(), set(), None
    for w in words:
        if run is not None and w.stem in (_FILLER_CI if run[0] == "ci_cd" else _FILLER):
            run.append(w.stem)
            continue
        if run and (run[-1] != "cloud" or run[0] in _CLOUDS):  # "Terraform Cloud" is a product of its own
            out.update(run[1:])
        elif run:
            kept.update(run[1:])
        run = [w.stem] if w.stem in _NAME_TOKENS and not w.sep.strip() else None
        kept.add(w.stem)
    if run and (run[-1] != "cloud" or run[0] in _CLOUDS):
        out.update(run[1:])
    elif run:
        kept.update(run[1:])
    return out - kept


_TOGETHER = re.compile(r"\b(?:between|together|same|simultaneous\w*|at once|combination|only|except)\b", re.I)


def _says_no(text: str) -> bool:
    return any(w.raw.lower() in _NEGATIVE for w in _lex(text))


_LONG_NAMES = re.compile(r"(?<![\w.+#@/])(?:" + "|".join(re.escape(s) for s in sorted(_NAMES, key=len, reverse=True) if " " in s) + r")(?![\w+#@])", re.I)
_GLUE = "\u2007"  # holds "New Relic" together while the text is cut at its spaces


def _items(text: str) -> list[tuple[list[str], bool | None]]:
    return [(parts, every) for _, parts, every in _lists(text)]


@lru_cache(maxsize=4096)
def _lists(text: str) -> tuple:
    """(the things, the text written out for each of them, all or any)"""
    cut = _cut(_LONG_NAMES.sub(lambda m: m[0].replace(" ", _GLUE), text))
    return tuple(([x.replace(_GLUE, " ").strip("() ") for x in things], [p.replace(_GLUE, " ") for p in parts], every) for things, parts, every in cut)


def _cut(text: str) -> list[tuple[list[str], list[str], bool | None]]:
    """The first list in a text, written out: ["used A in production", "used B in production"], and whether all of it is meant
    (True), any of it (False) or both words stand in it (None). Several ways to cut it when the first or last thing has more words."""
    cuts = [m for m in _BETWEEN.finditer(text) if m[0] != "/" or _tool(text[:m.start()].split()[-1:]) and _tool(re.split(r"[\s,;)?.]", text[m.end():])[:1])]
    out = []
    for first in range(len(cuts)):
        last = first
        while last + 1 < len(cuts) and _is_item(text[cuts[last].end():cuts[last + 1].start()]):
            last += 1
        if first and _is_item(text[cuts[first - 1].end():cuts[first].start()]):
            continue  # the middle of a list
        run = cuts[first:last + 1]
        head, tail = text[:run[0].start()].split(" "), text[run[-1].end():].split(" ")
        middle = [text[a.end():b.start()] for a, b in zip(run, run[1:])]
        words = {w for m in run for w in re.findall(r"and|or|&", m[0].lower())}
        every = None if "or" in words and words - {"or"} else "or" not in words
        for w0 in range(1, min(4, len(head))):
            if w0 > 1 and _stem(head[-w0].lower()) in _VERB_STEMS:
                break  # "build" belongs to every thing of the list
            for w1 in range(1, min(4, len(tail) + 1)):
                things = [" ".join(head[-w0:]), *middle, " ".join(tail[:w1])]
                if all(_is_item(x) for x in things) and (w0 == 1 or all(len(x.split()) > 1 for x in things[1:])) and (w1 == 1 or all(_own_noun(x) for x in things[:-1])):
                    out.append((things, [" ".join([*head[:-w0], x.strip("()"), *tail[w1:]]) for x in things], every))
    return out


def _own_noun(text: str) -> bool:
    """"Kafka topics" is a thing by itself; "Azure" in "Azure or AWS certifications" and "frontend" in "frontend and backend APIs" are not."""
    last = text.strip(" ()").split(" ")[-1]
    return last.lower().endswith("s") and not last.lower().endswith("ss") and not _tool([last]) and last.lower() not in _PLAIN_SKILLS


def _tool(word: list) -> bool:
    return bool(word) and any(w.stem in _NAME_TOKENS for w in _lex(word[0].replace(_GLUE, " ").strip("("), True))


def _is_item(text: str) -> bool:
    """The name of one thing: at most three words, no small word and no deed among them."""
    words = text.strip(" ()?.*").split(" ")
    return bool(words[0]) and len(words) <= 3 and not any(w.lower() in _LINK | _STOP | _NEGATIVE | {"you", "i"} or _is_verb(w) or w.lower().endswith("ing") and _stem(w.lower()) in _VERB_STEMS for w in words)


def _in_words(text: str) -> str:
    """Brackets as words: "tools (A, B)" are examples, "Kubernetes (EKS)" is both."""
    text = re.sub(r"(\S+)\s*\(([^()]+)\)", lambda m: f"{m[1]} and {m[2]}" if _tool([m[1]]) and _tool([m[2]]) and len(m[2].split()) == 1 else
                  f"{m[1]} such as {m[2]}" if _tool(m[2].replace(",", " ").split()[:1]) else m[0], text)
    return re.sub(r"(?i)\b(production|live) (?:environments?|systems?)\b", r"\1", text)


def _without_kind(text: str, item: str) -> str | None:
    """"web frameworks such as FastAPI" -> "FastAPI", when FastAPI is one or the kind says nothing ("tools")."""
    m = _EXAMPLE.search(text)
    if not m:
        return text
    kind = _meaning(m["kind"]) - _ANY_KIND
    names = {w.stem for w in _lex(item, True)}
    known = any(re.search(rx, m["kind"], re.I) and names & set(tools.split()) and not _meaning(re.sub(rf"(?:{rx})\w*", " ", m["kind"], flags=re.I)) - _ANY_KIND
                for rx, tools in _KINDS)  # every word of the kind: Docker is a container tool and no "container orchestration tool"
    return text[:m.start()] + ("" if not kind or known else m["kind"]) + text[m.end():]


_TAIL = re.compile(r"\s(?:in|at|during|on|for|under|within|across|as|over|using|with|via|through|by|to|into|from)\s", re.I)


def _deed_parts(text: str) -> tuple[list[str], bool] | None:
    """"Have you led a team and trained engineers?" -> both questions. A deed without its own object takes the one that follows."""
    words = text.split(" ")
    first = next((i for i, w in enumerate(words) if _is_verb(w) and w.lower() not in ("had", "experienced", "skilled") or w.lower().endswith("ing") and _stem(w.lower()) in _VERB_STEMS
                  or i > 1 and w.lower() in ("run", "cut", "set") and words[i - 1].lower() in ("you", "ever", "both", "also")), None)
    if not first:
        return None
    head, rest = " ".join(words[:first]), " ".join(words[first:]).rstrip(" ?.*")
    cuts = list(re.finditer(r"\s*,?\s+(and|or)\s+(?=(?:have |has )?([a-z]+))", rest))
    cuts = [m for m in cuts if _is_verb(m[2]) or m[2] in ("cut", "set", "run") or m[2].endswith("ing") and _stem(m[2]) in _VERB_STEMS]
    if not cuts or len({m[1] for m in cuts}) > 1:
        return None
    parts = [rest[a:b] for a, b in zip([0, *(m.end() for m in cuts)], [*(m.start() for m in cuts), len(rest)])]
    if len(cuts) and _TAIL.search(re.sub(r"^((?:have |has )?\w+) (?:for|on|in|at|with|to|from)\s", r"\1 ", parts[-1])):
        return None  # "built pipelines and ran clusters in production", "using Jenkins", "to AWS": it may be meant for both
    for i in range(len(parts) - 2, -1, -1):
        if len(parts[i].split()) == 1:
            parts[i] += " " + parts[i + 1].split(" ", 1)[-1] if " " in parts[i + 1] else ""
            if len(parts[i].split()) == 1:
                return None
    return [f"{re.sub(r'(?i) both$', '', head)} {p}" for p in parts], cuts[0][1] == "and"


def _together(values: list, every: bool | None) -> bool | None:
    if every is False:
        return True if True in values else False if set(values) == {False} else None
    if set(values) == {True}:
        return True
    return False if False in values and every else None


def _truth(text: str, simple, depth: int = 0) -> bool | None:
    """Is this so, going by single lines for each of its parts? simple(text) judges one part."""
    if (known := simple(text)) is not None or depth > 3 or len(text.split()) > 60 or _TOGETHER.search(text):
        return known
    if deeds := _deed_parts(text):
        return _together([_truth(p, simple, depth + 1) for p in deeds[0]], deeds[1])
    found = None
    for parts, every in _items(text):
        example = _EXAMPLE.search(text)
        listed = [_without_kind(p, p[example.end():].split(" ")[0]) if example and example.end() <= len(p) else p for p in parts]
        if depth < 2 and len(grid := [_items(p) for p in listed]) > 1 and all(grid) and every and grid[0][0][1] is not False:
            # "automation and CI/CD using Python and Jenkins": each deed with one of the tools, each tool for one of the deeds
            rows = [[_truth(x, simple, 4) for x in g[0][0]] for g in grid]
            if len({len(r) for r in rows}) == 1 and all(True in r for r in (*rows, *zip(*rows))) and not any(False in r for r in rows):
                return True
        value = _together([_truth(p, simple, depth + 1) for p in listed], every)
        if value is True:
            return True
        found = value if found is None else found
    return found


def _one_question(text: str, now: bool, lines: tuple) -> bool | None:
    """A yes/no question about one thing, against all lines. Lines that disagree give no answer."""
    variants = [text] if not _BACKEND.search(text) else [_BACKEND.sub(lambda m: f"backend {x}", text) for x in ("applications", "services", "APIs", "systems", "software")]
    variants += [_SYSTEMS.sub(lambda m: f"{m[1]} {x}", v) for v in variants if _SYSTEMS.search(v) for x in ("servers", "machines")]
    said = set()
    for variant in variants:
        words = _lex(variant)
        need = _hard(words) - _stems(_EASY)
        general = any(w.stem in _GENERIC_STEMS or w.stem in _stems("proficient skill experienced familiar understanding") for w in words)
        if not need or _MODAL.search(variant):
            return None
        deed = _asked_verb(words, need)
        general = general and (deed is None or words[deed].stem in _USES)  # "experience training people" is no use of a thing
        if general and deed is None:
            need -= _filler(words)
        asks_use = any(w.raw.lower() in ("experience", "experienced", "proficient", "skilled", "knowledge") for w in words)
        if asks_use and (name := next((n for n in need & _MADE_FOR.keys() if need - {n} <= _MADE_FOR[n]), "")):
            need, general, words = frozenset((name,)), True, ()
        for x in lines:
            if _HOLDING.match(variant) and _had(x):
                continue
            if now and (_asks_today(variant, words, need) or _asked_verb(words, need) is not None) and not _is_now(x, need):
                continue
            state = _states(need, general, words, x)
            if state and "product" in need and not any(_for_real_use(c) for c in x.clauses if need <= c.says):
                continue
            said.add(state)
    said.discard(None)
    return said.pop() if len(said) == 1 else None


def _for_real_use(clause: _Clause) -> bool:
    """"production clusters", not "a production manager" or "the production line"."""
    after = next((b.stem for a, b in zip(clause.words, clause.words[1:]) if a.stem == "product"), "")
    return after not in _COLLECTIVE | _stems("line manager support engineer people plan schedule worker staff")


def _number_in(q: _Question, line: _Line) -> set:
    """The numbers this line gives for exactly this count."""
    unit = q.noun[0] if q.noun and q.noun[0] in _YEARS else ""
    out = set()
    if line.label and line.kind == "duration":
        m = _AMOUNT.fullmatch(line.value)
        own = _meaning(line.label, True)
        has = _UNITS.get((m[2] or "").lower(), _stem((m[2] or "").lower()))
        asks = q.need - ({unit} if unit else set())
        same = own == asks or own == q.need or own - {"many", "how"} == q.need
        if same and has == unit:
            out.add(format(float(m[1]), "g"))
        return out
    for clause in line.clauses:
        rest = q.need - set(q.noun)
        if not rest <= clause.says or _negatives(clause) or _weak(clause, q.need | _stems("basic")):  # how many he taught basic Python
            continue
        words = clause.words
        if _somebody_else(clause.body) or q.need & _HELD and not _holds(q.need, clause):
            continue
        asked, only = _asked_verb(q.words, q.need), None
        if asked is not None and _first_verb(clause.body) is not None:   # "Managed 4 clusters with 3 people": 3 were not managed
            shift = len(words) - len(clause.body)
            only = {i + shift for j in _deeds(q.words[asked].stem, clause.body) if not _passive(clause.body, j)
                    for where, p in _roles(clause.body, j) if (where is None or where == "by" and unit == "percent" or where == "to" and clause.body[j].stem in _TELLS) and (h := _head(clause.body, p)) and h.stem in q.noun for i in p}
        for i, w in enumerate(words):
            if not w.stem.startswith("#") or only is not None and i not in only or i > 1 and words[i - 1].raw.lower() == "of" and words[i - 2].stem.startswith("#"):
                continue
            after = []
            for x in words[i + 1:i + 5]:
                if x.stem.startswith("#") or x.raw.lower() in ("to", "with", "for", "in", "from", "and", "by", "at"):
                    break
                after.append(x.stem)
            before = " ".join(x.raw.lower() for x in words[max(0, i - 2):i])
            if i > 1 and words[i - 1].raw.lower() in ("to", "or", "and") and (words[i - 2].stem.startswith("#") or words[i - 2].raw.lower() == "up") or words[i + 1:i + 3] and words[i + 1].raw.lower() in ("to", "or") and words[i + 2].stem.startswith("#"):
                continue  # "up to 15", "10 to 15": no one number
            if only is not None and before.endswith(" to"):
                before = ""  # "to 15 students": they are who he taught, no limit
            if set(q.noun) <= set(after) and not re.search(r"\b(?:over|about|than|to|nearly|almost|around|approximately|least|most|under|every|each)$", before):
                out.add(w.stem[1:])
    return out


def _years_of(name: str, data: str) -> set:
    return {float(_AMOUNT.fullmatch(x.value)[1]) / (12 if "month" in x.value.lower() else 1) for x in _profile(data)
            if x.kind == "duration" and _meaning(x.label, True) == {name}}


def _most_used(name: str, rivals, data: str) -> bool:
    """One of several was used most: only recorded durations can say so."""
    others = [r for r in rivals if r != name and any(_is_used(r, x) for x in _profile(data))]
    if not others:
        return True
    mine = _years_of(name, data)
    return len(mine) == 1 and all(len(y := _years_of(o, data)) == 1 and max(y) < max(mine) for o in others)


# ------------------------------------------------------------------------------------------------ the public checks
_OWNER_ONLY = re.compile("|".join((
    r"\brelatives?\b|\brelated to\b(?! (?:the|this|your) (?:job|role|position|vacancy|work|field)\b)|\bfamily\b|\bfriends?\b|\bknow (?:anyone|anybody|someone|any)\b|\brefer(?:red|ral)\b|\bacquaint|\bspouse\b",
    r"\bappl(?:ied|y|ication)\b.*\b(?:before|previously|past|earlier|already|us|with|to)\b|\binterviewed\b|\b(?:our|the|an?) (?:\w+ )?(?:interview|test|assessment|assignment)\b",
    r"\b(?:worked|employed|interned|been an? \w*\s?employee)\b.*\b(?:us|here|this (?:company|organi[sz]ation|employer))\b|\b(?:former|current|previous|ex)[- ]employee\b",
    r"\bdismiss|\b(?:been|were|ever|you) (?:\w+ )?(?:terminated|fired|suspended|disciplined)\b|\blaid off\b|\bmisconduct\b|\basked to (?:leave|resign)\b|\bdisciplinary\b",
    r"\bhealth(?! ?checks?|care| care)\b|\bmedical\b|\bdisab\w+|\billness|\bsmok(?:e|er|ing)\b(?! tests?)|\balcohol|\bdrugs?\b|\btobacco|\bvaccin|\bpregnan|\bblood\b|\ballerg|\bhandicap",
    r"\bcrim(?:e|es|inal)\b|\bconvict|\barrest|\bfelony|\boffen[cs]es?\b|\blawsuit|\blitigation|\bbankrupt|\bbackground (?:check|verif|screen|investig)|\bpolice\b",
    r"\bvisas?\b|\bsponsor|\bwork (?:permit|authori[sz]ation)|\bright to work|\bauthori[sz]ed to work|\bcitizen|\bnationality|\bimmigra|\bgreen card|\bresiden(?:t|cy)\b",
    r"\bbond\b|\bnon[- ]?(?:compet|solicit|disclos)|\bconflicts? of interest|\bagreements?\b|\bnda\b",
    r"\bsalary|\bctc\b|\bcompensation\b|\b(?:pay|bonus|stipend|hike|allowance)\b|\bremuneration",
    r"\b(?:marital|married|children|religio\w*|caste|gender|sex|race|ethnic\w*|veteran|pronouns?|hometown|date of birth|born|birth|age)\b",
    r"\b(?:passport|aadha?ar|pan (?:card|number)|ssn|social security|national id|voter id|bank account|otp|password|captcha)\b",
    r"\bown (?:an? )?(?:car|vehicle|bike|laptop|computer|two.?wheeler)\b|\b(?:laptop|vehicle)\b.*\bown\b",
    r"^(?:please )?(?:rate|score)\b|\bon a scale\b|\bavailab(?:le|ility)\b|\bnotice\b|\bwhen can you\b|\bhear(?:d)? about\b|\bdevice type\b",
)), re.I)
# What an open question calls one thing and his story another: only to see whether the story is about it, never as a proof.
_SAME_STORY = tuple(frozenset(_stem(w) for w in words.split()) for words in (
    "challenge challenging hard difficult difficulty tough tricky complex complicated", "disagreement disagree argue argued argument conflict dispute quarrel",
    "mistake error failure failed wrong", "achievement accomplishment proud success", "pressure stress deadline urgent", "improve improvement faster better optimise optimize", "customer client stakeholder user ticket"))
_ASK_KINDS = frozenset("text textarea number radio select checkbox".split())
_ASKER = re.compile(r"\b(?:tell|give|share with|walk|help|show|let)\s+us\b", re.I)
# "Have you given vaccinations and cared for children?" asks a nurse about her work, "Do you have children?" does not.
_AT_WORK = re.compile(r"\b(?:given|gave|giving|administered|administering|cared for|worked with|taught|treated|looked after|nursed) (?:(?!your\b)\w+ ){0,3}(?:vaccin\w+|children)\b", re.I)
_THEIRS = re.compile(r"\b(?:us|our|we|here|this (?:company|organi[sz]ation|employer))\b", re.I)


def meaning(text: str) -> frozenset:
    """The meaning of the words of a text, small and general words left out: what a line and a question may share."""
    return _meaning(str(text or ""))


def used(skill: str, data: str) -> bool | None:
    """Has he used this one thing, going by single lines of the profile? Lines that disagree, and lines that say nothing: None."""
    said = {_is_used(_token(skill), x) for x in _profile(data)} - {None}
    return said.pop() if len(said) == 1 else None


def may_ask_model(a, kind: str) -> bool:
    """One filter for both model paths: is this a question the text of a profile can answer at all?"""
    if qm.always_asked(a):
        return False  # a PAN, Aadhaar or passport number: no model, whatever the question looks like
    if (str(kind or "text").strip().lower() not in _ASK_KINDS or a.shape != "question" or a.subject != "me" or a.negated is None or a.entry > 1
            or a.parts or a.wants == "rating" or not qm.stands_alone(a)):
        return False
    if a.topic and not a.rest and a.topic not in ("skill_presence", "skills"):
        return False  # understood completely: the stored fact answers it, or the profile has none, or two that disagree
    text = _REASON.sub("", qm.clean(a.english))
    if _OWNER_ONLY.search(_AT_WORK.sub(" ", text)) or re.search(r"\bcaptcha\b|\bi (?:agree|accept|consent|confirm|certify|declare)\b", text, re.I):
        return False
    # "our office", "worked here": only an open text may talk about the employer.
    asked = text if text.isupper() else re.sub(r"\bUS\b", "U.S.", text)  # "US GAAP" is not "us"
    return bool(_NARRATIVE.match(text)) or not _THEIRS.search(_ASKER.sub(" ", asked))


def can_be_proven(a, data: str, options: list | None = None) -> bool:
    """False for a yes/no question whose answer stands nowhere in the profile: no reply of a model could pass, so none is asked."""
    options = [str(o) for o in options or [] if str(o).strip()]
    q = _question(a, tuple(options))
    if q is None:
        return False  # it can be read in two ways
    if q.form != "yesno":
        return True
    lines = list(_profile(data))
    return any(not _judge(a, [answer], False, lines, data, options) for answer in options or ("Yes", "No"))


def missing(a, data: str, options: list | None = None) -> str:
    """The things a yes/no question names that no line of the profile covers, as words for him; "" when it is not about single things."""
    q = _question(a, tuple(str(o) for o in options or [] if str(o).strip()))
    if q is None or q.form != "yesno":
        return ""
    every, gaps = _profile(data), []
    text = _in_words(q.text).strip(" ?.*")
    now = bool(re.match(r"\W*(?:do|are) you\b(?! have\b)", text, re.I))

    def simple(part):
        return _one_question(part, now, every)

    def walk(part: str, depth: int = 0) -> None:
        if depth > 3 or _truth(part, simple) is not None:
            return
        if deeds := _deed_parts(part):
            for p in deeds[0]:
                walk(p, depth + 1)
            return
        cuts = [(things, [_truth(p, simple, 1) for p in parts]) for things, parts, _ in _lists(part)]
        if best := max(cuts, key=lambda c: sum(v is not None for v in c[1]), default=None):
            if any(v is not None for v in best[1]) or all(_tool([t.replace(" ", _GLUE)]) for t in best[0]):
                gaps.extend(t for t, v in zip(*best) if v is None)
    walk(text)
    return ", ".join(dict.fromkeys(gaps))


def expects(a, options: list | None = None, several: bool = False) -> str:
    """What an answer has to look like to pass this check, for the request to the model."""
    q = _question(a, tuple(str(o) for o in options or [] if str(o).strip()))
    if q is None:
        return ""
    if options:
        return "every option that is true, copied exactly" if several else "one option, copied exactly"
    return {"yesno": "Yes or No, nothing else", "number": "only the number", "prose": "2 to 4 full sentences that begin with I, each saying what one line says",
            "value": "a short value copied from one line; for an open question 2 to 3 full sentences that begin with I"}[q.form]


def supports(a, answer, quote: str, data: str, options: list | None = None) -> str:
    """"" when the quoted line of the profile proves this answer to this question, else the reason. For a question with several
    ticks `answer` may be the list of all chosen options."""
    options = [str(o) for o in options or [] if str(o).strip()]
    several = isinstance(answer, (list, tuple))
    chosen = [str(x) for x in answer] if several else [str(answer or "").strip()]
    if not any(x.strip() for x in chosen):
        return "The answer is empty."
    lines = _quoted(quote, data)
    if not lines:
        return "The quote is not in the profile."
    why = _judge(a, chosen, several, lines, data, options)
    if why and (q := _question(a, tuple(options))) and q.form == "prose" and {w.stem for w in q.words} & _NAME_TOKENS:
        return why  # that the name stands somewhere in the profile does not make the text one about it
    # The model may point to one line of several, or to the wrong one: the profile as a whole decides, line by line.
    return why and (_judge_all(a, tuple(chosen), several, data, tuple(options)) and why)


@lru_cache(maxsize=4096)
def _judge_all(a, chosen: tuple, several: bool, data: str, options: tuple) -> str:
    return _judge(a, list(chosen), several, list(_profile(data)), data, list(options))


def _judge(a, chosen: list, several: bool, lines: list, data: str, options: list) -> str:
    q = _question(a, tuple(options))
    if q is None:
        return "The question can be read in two ways."
    if options and any(sum(qm._fold(o) == qm._fold(x) for o in options) != 1 for x in chosen):
        return "The answer is not one of the choices."
    if q.form == "yesno":
        return _check_yes_no(q, a, chosen[0], lines, data)
    if q.form == "number":
        return _check_number(q, chosen[0], lines, data)
    if q.form == "choice":
        return _check_choice(q, chosen, lines, data, options, several)
    if q.form == "value":
        why = _check_value(q, chosen[0], lines, data)
        if not why or not re.match(r"\W*(?:i|my)\s", chosen[0], re.I) or len(chosen[0].split()) < 5:
            return why
        # A question like "What are your strengths?" answered in sentences: prose_ok proves them, here only: is that what was asked?
        named = _all(_lex(chosen[0]))
        named |= {s for rx, tools in _KINDS if named & set(tools.split()) for m in [re.search(rx, q.text, re.I)] if m for s in _meaning(m[0])}
        return "" if q.need and q.need - _VAGUE - _SUPERLATIVE <= named else why
    # A text of its own words, each proven by prose_ok, is about the question when it names what is asked.
    if why := _about(q, frozenset(s for x in lines for c in x.clauses for s in c.says.union(c.topic, *x.around)) | _all(_lex(chosen[0]))):
        return why
    if re.search(r"\b(?:current|present)\b", q.text, re.I) and any(re.search(r"\d{4}", " ".join(y := set().union(*x.around))) and "present" not in y for x in lines):
        return "The quoted line is about an earlier job."
    words = _lex(chosen[0])
    return "" if len(words) >= 4 and any(_does(w) for w in words) else "A question like this needs a sentence."


def _about(q: _Question, said: frozenset) -> str:
    """"" when words of this meaning are about what an open question asks."""
    if _WHY.search(q.text):  # what he likes about the job: the employer's name can not stand in his profile
        q = q._replace(words=tuple(w for w in q.words if w.stem in _NAME_TOKENS or w.raw.islower()), need=q.need - {w.stem for w in q.words if not w.raw.islower() and w.stem not in _NAME_TOKENS})
    named = {w.stem for w in q.words if w.stem in _NAME_TOKENS or w.raw[:1].isupper() and w is not q.words[0] and w.stem in q.need}
    if q.need == {"cloud"} and said & _CLOUD_WORDS:
        said |= {"cloud"}
    for rx, names in _KINDS:   # "your monitoring work" is about Prometheus too
        if (kind := re.search(rx, q.text, re.I)) and said & set(names.split()):
            said |= _meaning(kind[0])
    for same in _SAME_STORY:
        if same & said:
            said |= same
    if named and not named & said:
        return "The quoted line does not name what the question asks about."
    if not named and q.need - _VAGUE and not (q.need - _VAGUE) & said:
        return "The quoted line is about something else."
    return ""


def _polarity(text: str) -> bool | None:
    m = re.match(r"\W*(yes|yeah|yep|true|i have(?! not| never)|i do(?! not)|i am(?! not)|no|nope|false|i have not|i have never|i do not|i am not)\b", text.replace("n't", " not"), re.I)
    return None if not m else m[1].lower() in ("yes", "yeah", "yep", "true", "i have", "i do", "i am")


def _check_yes_no(q: _Question, a, answer: str, lines: list, data: str) -> str:
    says = _polarity(answer)
    if says is None:
        return "The answer is neither yes nor no."
    if _CERTIFICATE.search(q.text) and any(re.match(r"certificat\w* ?\d* (?:status|expir\w*|valid\w*|end)\b", x.label, re.I) and (
            _NOT_HELD.search(x.value) or any(int(y) <= date.today().year for y in re.findall(r"\b20\d\d\b", x.value)))
            or _CERTIFICATE.search(x.text) and re.search(r"\b(?:expired?|lapsed|invalid|not valid|no longer|not renewed)\b", x.text, re.I) and q.need & frozenset().union(*(c.says for c in x.clauses)) - _meaning("certificate certified licence license")
            for x in _profile(data)):
        return "A certificate of the profile may have expired."
    if re.match(r"\W*(?:have|has|had|did|do|does|are|is|was|were)\s+(?!you\b|not\b)", q.text, re.I):
        return "The question is not about what he did."
    why = _check_plain_yes_no(q, a, answer, says, lines, data)
    if not why or a.scope.limit == "strong" or _says_no(q.text):
        return why
    fact = _whole_truth(q, data)
    extra = _meaning(re.sub(r"^\W*(?:yes|no|true|false|yeah|yep|nope)\b", "", answer, flags=re.I)) - q.need
    return why if fact is None or says != (fact != q.turned) or extra else ""


@lru_cache(maxsize=2048)
def _whole_truth(q: _Question, data: str) -> bool | None:
    every = _profile(data)
    if re.search(r"\bat work\b|\bprofessional", q.text, re.I):
        every = tuple(x for x in every if not _SCHOOL.search(x.text))
    text = _in_words(re.sub(r"\s*\b(?:before|previously|at work)\W*$", "", q.text, flags=re.I)).strip(" ?.*")
    now = bool(re.match(r"\W*(?:do|are) you\b(?! have\b)", text, re.I))
    return _truth(text, lambda part: _one_question(part, now, every))


def _check_plain_yes_no(q: _Question, a, answer: str, says: bool, lines: list, data: str) -> str:
    general = any(w.stem in _GENERIC_STEMS for w in q.words)
    if _MODAL.search(q.text):  # what he would do stands in the profile as a preference, never in the story of his work
        lines = [x for x in lines if x.kind == "flag"]
    if a.topic == "skill_presence" and not a.rest and a.scope.skill:
        listed = a.scope.skill.split(", ")
        # "Windows or Linux servers": servers of both, so "Windows: 2 years" is no proof
        if any(" " in long and " " not in short and any({long.split()[0], short} <= set(tools.split()) for _, tools in _CLASSES) for long in listed for short in listed):
            return "The question names more than the profile was searched for."
        names = [frozenset((_token(s),)) if _token(s) in _NAME_TOKENS else _meaning(s, True) for s in listed]
        if a.scope.limit == "strong" and not any({_stem(w) for w in ("strong", "expert", "advanced", "extensive", "solid", "deep")} & c.says for x in lines for c in x.clauses):
            return "How strong the experience is stands nowhere in the profile."
        if any(w.raw[:1].isupper() and w is not q.words[0] and w.stem in q.need and not any(w.stem in n for n in names) for w in q.words):
            return "The question names more than the profile was searched for."
        every = _profile(data)
        if re.search(r"\bat work\b|\bprofessional", q.text, re.I):
            lines, every = ([x for x in xs if not _SCHOOL.search(x.text)] for xs in (lines, every))
        proven = [({_states(n, True, (), x) for x in lines}, {_states(n, True, (), x) for x in every}) for n in names]
        yes = [True in all_ and False not in all_ for _, all_ in proven]
        no = [False in all_ and True not in all_ for _, all_ in proven]
        if not any(True in here or False in here for here, _ in proven):
            return "The quoted line does not say this."
        if any(no) and not any(False in here for here, _ in proven):
            return "The quoted line does not say this."  # a No has to be quoted itself
        fact = (True if any(yes) else False if all(no) else None) if a.scope.limit == "any" else (True if all(yes) else False if any(no) else None)
    else:
        if re.search(r"\bat work\b|\bprofessional", q.text, re.I):
            lines = [x for x in lines if not _SCHOOL.search(x.text)]
        if _asks_today(q.text, q.words, q.need):
            lines = [x for x in lines if _is_now(x, q.need)]
        elif _HOLDING.match(q.text):
            lines = [x for x in lines if not _had(x)]
        here = {_states(q.need, general, q.words, x) for x in lines} - {None}
        if len(here) != 1:
            return "The quoted line does not say this." if not here else "Two lines of the profile disagree."
        fact = here.pop()
        if (not fact) in {_states(q.need, general, q.words, x) for x in _profile(data)}:
            return "Two lines of the profile disagree."
    if fact is None:
        return "The profile does not say this for everything the question names."
    if says != (fact != q.turned):
        return "The quoted line says the opposite."
    extra = _meaning(re.sub(r"^\W*(?:yes|no|true|false|yeah|yep|nope)\b", "", answer, flags=re.I)) - q.need
    said = frozenset(s for x in lines for c in x.clauses for s in c.says)
    return "" if extra <= said else "The answer says more than the quoted line."


def _check_number(q: _Question, answer: str, lines: list, data: str) -> str:
    found = {n for x in lines for n in _number_in(q, x)}
    if not found:
        return "The quoted line gives no number for this question."
    if len(found | {n for x in _profile(data) for n in _number_in(q, x)}) > 1:
        return "The profile gives different numbers for this."
    words = _lex(answer)
    if [w.stem[1:] for w in words if w.stem.startswith("#")] != [found.pop()]:
        return "The number is not the one in the quoted line."
    said = frozenset(s for x in lines for c in x.clauses for s in c.says) | _all(q.words)
    units = {w.stem for w in words} & _YEARS
    if units and not units <= set(q.noun[:1]):
        return "The answer counts in another unit than the question."  # "6 years" for six weeks
    return "" if {w.stem for w in words if not w.stem.startswith("#")} <= said | _STOP_STEMS else "The answer says more than the quoted line."


def _last(text: str) -> str:
    words = [w for w in _lex(text, True) if w.stem not in _STOP_STEMS and not w.stem.startswith("#")]
    return words[-1].stem if words else ""


def _option_names(option: str) -> list[frozenset]:
    outer = re.sub(r"\([^)]*\)", " ", option)
    return [s for s in (_meaning(t, True) for t in dict.fromkeys((option, outer, *re.findall(r"\(([^)]{2,})\)", option)))) if s]


def _check_choice(q: _Question, chosen: list, lines: list, data: str, options: list, several: bool) -> str:
    if any(_NO_CHOICE.match(x.strip()) for x in chosen):
        return "That none or another one applies stands nowhere in the profile."
    if q.need & {"our", "we", "us"}:
        return "The question is about the employer."
    general = any(w.stem in _GENERIC_STEMS for w in q.words)
    most = q.need & _SUPERLATIVE if general else frozenset()
    need = q.need - most
    loose = _meaning(q.kind) if q.kind else frozenset()

    def named(option: str, where) -> bool:
        for names in _option_names(option):
            for x in where:
                if len(names) == 1 and general and not need:
                    if _is_used(next(iter(names)), x):
                        return True
                    continue
                if x.label and x.kind in ("value", "duration", "flag"):
                    label = _meaning(x.label, True)
                    if x.kind == "value" and label and label <= need | loose and need <= label and names == _meaning(x.value, True):
                        return True
                    continue
                for c in x.clauses:
                    if names | need <= c.says and names & c.says and not _negatives(c) and not _weak(c, need | names) and (c.verb or need) and (need or general) \
                            and _fits(q.words, need | names, c, _last(option)) and (not general or _in_use(names, c, q.words) or need & _HELD):
                        return True
        return False
    here = [o for o in options if named(o, lines)]
    longer = [o for o in here if any(o != p and set(_norm(o).split()) < set(_norm(p).split()) for p in here)]
    here = [o for o in here if o not in longer]
    picked = {qm._fold(x) for x in chosen}
    every = [o for o in options if o not in longer and named(o, _profile(data))]
    if several:
        written = {s for x in _profile(data) for c in x.clauses for s in _all(_itself(c.words))}
        must = {qm._fold(o) for o in every if any(n <= written for n in _option_names(o))}  # AWS may be left out when only EKS is written
        if not must <= picked <= {qm._fold(o) for o in every} or not here:
            return "The profile does not name exactly these choices."
        return ""
    if not here or picked - {qm._fold(o) for o in here}:
        return "The quoted line does not name this choice."
    if most:
        name = next((next(iter(n)) for n in _option_names(chosen[0]) if len(n) == 1), "")
        rivals = [next(iter(n)) for o in options for n in _option_names(o) if len(n) == 1]
        return "" if name and _most_used(name, rivals, data) else "The profile does not say which one was used most."
    return "" if len(every) == 1 else "More than one choice fits the profile."


def _check_value(q: _Question, answer: str, lines: list, data: str) -> str:
    tools = next((frozenset(names.split()) for rx, names in _CLASSES if q.kind and re.search(rx, q.kind.lower().replace("/", ""))), frozenset())
    general = any(w.stem in _GENERIC_STEMS for w in q.words)
    if "skill" in q.need and q.need <= _SKILLS_ASKED:
        things = [_meaning(t, True) for t in re.split(r"\s*[,;\n]\s*(?:and\s+)?|\s+(?:and|&)\s+", answer.strip(" .")) if t.strip()]
        return "" if things and all({_states(t, True, (), x) for x in _profile(data)} - {None} == {True} for t in things) else "The profile does not name each of these as used."
    kind = _meaning(q.kind) if q.kind else frozenset()
    given = _meaning(answer, True) if len(answer.split()) <= 4 else _meaning(answer)
    if tools and general and len(answer.split()) <= 12 and given and given <= tools:
        need = q.need - kind - _SUPERLATIVE
        for name in given:
            if not any(_is_used(name, x) and (not need or any(need | {name} <= c.says for c in x.clauses)) for x in lines):
                return "The quoted line does not say this."
        proven = {t for t in tools if any(_is_used(t, x) for x in _profile(data))}
        if q.need & _SUPERLATIVE:
            return "" if len(given) == 1 and _most_used(next(iter(given)), tools, data) else "The profile does not say which one was used most."
        return "" if not re.search(r"s$", q.kind.strip()) or given == proven else "The profile names more of these."
    for x in lines:
        if q.need == _HELD_CERTIFICATE and _NUMBERED.fullmatch(x.label):
            own = {_norm(y.value) for y in _profile(data) if _NUMBERED.fullmatch(y.label)}
            return "" if {_norm(p) for p in re.split(r"\s*[,;\n]\s*", answer) if p.strip()} == own else "The profile names other certificates."
        if x.label and x.kind != "prose":
            label = _meaning(x.label) - {"name"}
            if label and label == q.need and _norm(answer) == _norm(x.value):
                others = {_norm(y.value) for y in _profile(data) if y.label and _meaning(y.label) - {"name"} == label}
                return "" if len(others) == 1 else "Two lines of the profile disagree."
            continue
        if not _whole_piece(answer, x) or _norm(answer) not in x.whole and not q.need <= _all(_lex(answer)):
            continue  # "2024" or "Kubernetes" cut out of a line on a certificate does not say which one it is
        for c in x.clauses:
            if q.need and q.need <= c.says and given and given <= c.says and not _negatives(c) and not _weak(c, q.need | given) and _fits(q.words, q.need | given, c, "" if q.need & _HELD else _last(answer)):
                return _other_lines(q, x, given, data)
        said = frozenset(s for c in x.clauses for s in c.says)
        if q.need and q.need <= said and given <= said and _norm(answer) in x.plain and not any(_somebody_else(c.body) or q.need & _HELD and not _holds(q.need, c) for c in x.clauses):  # the whole line, copied
            return _other_lines(q, x, given, data)
    return "The quoted line does not name what the question asks about."


_SKILLS_ASKED = _stems("skill relevant related job role position key technical core required applicable list")
_HELD_CERTIFICATE = frozenset((_stem("certificate"),))
_NUMBERED = re.compile(r"certificate \d{1,2} name", re.I)


def _whole_piece(answer: str, line: _Line) -> bool:
    """The answer is the line or runs from one of its separators to another, so no word of a name or title is lost."""
    pieces = [p for p in (_norm(t) for t in re.split(r"[,;()|]|\s-\s|(?<=[.!?])\s", line.value)) if p]
    want = _norm(answer)
    return want in line.whole or any(want == " ".join(pieces[i:j]) for i in range(len(pieces)) for j in range(i + 1, len(pieces) + 1))


def _other_lines(q: _Question, line: _Line, given: frozenset, data: str) -> str:
    """"Which certifications do you hold?" answered with one of two."""
    if not q.kind or not q.kind.strip().lower().endswith("s"):
        return ""
    for x in _profile(data):
        if x.plain != line.plain and any(q.need <= c.says and not _hard(c.words) - q.need <= given for c in x.clauses):
            return "The profile names more of these."
    return ""


# ------------------------------------------------------------------------------------------------ written text
_TEMPLATE = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]+>|_{3,}|\.{4,}|\bx{3,}\b|\blorem ipsum\b|\b(?:insert|your|the) (?:company|name|achievement|role|job title) here\b|```", re.I)
_LEAD_IN = re.compile(r"^\W*(?:sure|certainly|of course|absolutely|okay|here (?:is|are)|here's|below is|answer|response|draft|as requested|suggested)\b\s*(?:[:,!.-]|(?:the|an?|my|your)\b)|"
                      r"\blet me know if\b|\bhope this helps\b|\bfeel free to\b|\((?:most suitable|best (?:match|fit)|based on [^)]*)\)", re.I)
_MACHINE = re.compile(r"\bas an? (?:ai|artificial|language model|llm|assistant|chatbot|virtual)\b|\blanguage model\b|\bchatgpt\b|\bopenai\b|\bi(?:'m| am) an? (?:ai|assistant|bot)\b|"
                      r"\b(?:source_quote|missing_reason|system prompt|master profile|output contract)\b|\bRULE:|\b(?:according to|based on|in|from) (?:my|the|your) (?:profile|resume|cv|data)\b|\bthe (?:candidate|applicant)\b|"
                      r"\bnot (?:stated|mentioned|specified|provided)\b", re.I)
_PRIVATE = re.compile(r"\S+@\S+\.\w+|(?<!\w)\+?\d[\d ()-]{8,}\d(?!\w)|\b(?:ctc|salary|lpa|inr)\b|\u20b9|\bnotice period\b", re.I)
_SOFT = _STOP_STEMS | _GENERIC_STEMS | frozenset(_stem(w) for w in """role job position project example such including include using use skill hand while during through along
part way well very really bring apply contribute add value opportunity because since both then currently practical background thank""".split())
_WISH = re.compile(r"\bi(?:'d| would| will|'ll)? ?(?:would )?(?:also )?(?:really )?(?:like to|love to|want to|look forward|am (?:very |really |also )?(?:excited|interested|keen|drawn|eager|looking forward|applying)|hope to|would be (?:glad|happy|excited)|"
                   r"am confident|believe)\b|\bi(?:'m) (?:very |really )?(?:excited|interested|keen|drawn|eager)\b", re.I)
_INTRO = re.compile(r"\W*(?:as|at|in|during|while|with|for|on|from|through|since|after|before|within)\b(?!.*\bi\b)", re.I)
_OF_JOB = re.compile(r"^(?:your|this|the (?:role|position|job|team|company)|it|its|that)\b", re.I)
# A sentence about the job that speaks of him after all: "someone who has run Istio, like me", "running Istio again".
_ABOUT_HIM = re.compile(r"\b(?:i|my|mine|myself|again|continue\w*|keep|further|deepen|someone|somebody|years|practice|expertise|experience|experienced|background|knowledge|track record|skilled|proven|expert|specialist)\b"
                        r"|(?<!interests )(?<!excites )(?<!attracts )(?<!lets )(?<!allows )(?<!gives )(?<!helps )(?<!for )(?<!to )(?<!drives )(?<!motivates )\bme\b|\b(?:engineer|person|developer|candidate|professional)s? (?:who|with|that)\b", re.I)
_OWN_PART = re.compile(r"\b(?:my|i have|i've|i had|i can|i am an?|i'm an?|as an?|having|i bring|i also|i (?=\w+ed\b)|i (?=(?:" + "|".join(k for k in _IRREGULAR if k not in ("set", "left", "found")) + r")\b))(?!\s+(?:interest|application|next|career|goal)\b)\s*(.*?)(?=[,.;]|\b(?:to|for|at|because|and i)\b|$)", re.I)


_language = lru_cache(maxsize=1024)(qc.detect_language)


@lru_cache(maxsize=256)
def _known(text: str) -> frozenset:
    return _all(_lex(text)) | _all(_lex(text, True))


def _their_words(a, job: dict) -> frozenset:
    return _known(" ".join([qm.clean(a.english), *(str(job.get(k) or "") for k in ("company", "title", "location", "description"))]))


def prose_ok(a, text: str, quote: str, data: str, job: dict) -> str:
    """"" when a written answer can go to the employer, else the reason. The text is never repaired."""
    text = qm.clean(text)
    if not text:
        return "The answer is empty."
    for rx, why in ((_TEMPLATE, "The text still has a gap to fill in."), (_LEAD_IN, "The text talks about the answer instead of giving it."),
                    (_MACHINE, "The text sounds like a machine or repeats its instructions."), (_PRIVATE, "The text gives a private detail nobody asked for.")):
        if rx.search(text):
            return why
    if len(text.split()) > 3 and _language(text) != "en" and not (_language(text) == "und" and _mostly(text, data)):
        return "The text is not in the language of the form."
    source = _quoted(quote, data)
    if not source:
        return "The quote is not in the profile."
    job = job or {}
    own, theirs = _said(data), _their_words(a, job)
    said = frozenset(s for x in source for c in x.clauses for s in c.says | c.topic)
    words = _lex(text)
    if all(w.stem.startswith("#") or w.stem in _YEARS or w.stem in _STOP_STEMS for w in words) and {w.stem for w in words} - _STOP_STEMS <= said:
        return ""   # a bare number: supports() has compared it with the line
    yes_no = re.match(r"\W*(?:yes|no)\b\W*", text, re.I)
    if yes_no:
        text = text[yes_no.end():]
        words = _lex(text)
    if _hard(words) - _SOFT and not (_hard(words) - _SOFT) & said:
        return "The quoted line is about something else."
    for sentence in _sentences(text):
        if why := _check_sentence(sentence, data, job, own, theirs):
            return f'{why} "{sentence[:110]}"'
    return ""


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _check_sentence(sentence: str, data: str, job: dict, own: frozenset, theirs: frozenset) -> str:
    if _WISH.search(sentence) or _OF_JOB.match(sentence) or _starts_with(sentence, str(job.get("company") or "")):
        return _check_wish(sentence, own, theirs, data)
    if any(_norm(sentence) in x.whole for x in _profile(data)):
        return ""
    no, intro, parts = "The text claims something the profile does not say.", "", _split(sentence)
    # "I built pipelines and managed clusters at NewCo": who reads it takes both to be there
    shared = re.search(r"\s(?:at|using) .*$", parts[-1].rstrip(" .")) if len(parts) > 1 else None
    for part in parts:
        if shared and part is not parts[-1] and not _INTRO.match(part) and _first_verb(_lex(part)) is not None and not re.search(r"\s(?:at|using|with|for|in|via|by) ", part) and not _told(f"{intro}{part.rstrip(' .,')}{shared[0]}", data):
            return no
        if _INTRO.match(part) and part.strip() != sentence.strip():
            intro = part + ", "  # "At CloudCo, I ..." is told together with what follows
            continue
        if not _told(intro + part, data):
            return no
        intro = ""
    return no if intro and not _told(intro, data) else ""


# A sentence that lives from the one before it.
_POINTS_BACK = re.compile(r"\W*(?:this|that|these|those|it|its|they|them|their|he|she|both|there|then|but|however|so|therefore|thus|as a result|instead|after that|since then|the (?:same|latter|former|result))\b", re.I)


_CAVEAT_DROP = re.compile(r"\b(?:however|but|although|except|only|never|not|haven't|didn't|don't|isn't|cannot|can't|without|unless|limit\w*|not\s+yet)\b|n't\b", re.I)


def proven_part(a, text: str, quote: str, data: str, job: dict) -> str:
    """The text without the sentences that the profile does not say, when the rest still answers the question; else ""."""
    text = qm.clean(text)
    q = _question(a, ())
    if q is None or q.form not in ("prose", "value") or not q.need - _VAGUE or _TEMPLATE.search(text) or _LEAD_IN.search(text):
        return ""
    job = job or {}
    own, theirs = _said(data), _their_words(a, job)
    every, kept, gone = _sentences(text), [], False
    dropped_after_kept = []
    for sentence in every:
        gone = bool(_MACHINE.search(sentence) or _PRIVATE.search(sentence) or gone and _POINTS_BACK.match(sentence) or _check_sentence(sentence, data, job, own, theirs))
        if not gone:
            kept.append(sentence)
        elif kept:
            dropped_after_kept.append(sentence)
    if any(_CAVEAT_DROP.search(s) for s in dropped_after_kept):
        return ""  # dropping a trailing caveat or negation can turn a qualified claim into an unqualified one
    if _WHY.search(q.text) and not any(_WISH.search(s) for s in kept):
        return ""  # facts without the reason do not say why
    if len(kept) == len(every) or not any(re.search(r"\bi\b", s, re.I) and not _WISH.search(s) for s in kept):
        return ""
    left = " ".join(kept)
    if q.form == "prose" and _about(q, _all(_lex(left))):
        return ""  # the sentence about the question was the one that had to go
    return left if not supports(a, left, quote, data) and not prose_ok(a, left, quote, data, job) else ""


_HIS_DUTIES = re.compile(r"job \d+ (?:tasks|duties|results)|project \d+ my part", re.I)


def own_lines(a, quote: str | None, data: str, job: dict) -> str:
    """An open question answered with his own sentences out of the lines the model chose, when the model's words stay unproven.
    quote None: out of all his lines, for a question that names tools or a kind of tool."""
    q = _question(a, ())
    if q is None or q.form != "prose" or not q.need - _VAGUE or _WHY.search(q.text):
        return ""  # "Describe your current position": nothing tells which of his lines is meant
    ends = {m[1]: x.value.strip().lower() for x in _profile(data) if (m := re.fullmatch(r"job (\d+) end", x.label, re.I))}
    wanted = {w.stem for w in q.words} & _NAME_TOKENS | {t for rx, tools in _KINDS if re.search(rx, q.text, re.I) for t in tools.split() if t in _NAME_TOKENS}
    if quote is None and not 0 < len(wanted) < 30:
        return ""
    out, used = [], []
    for line in _profile(data) if quote is None else _quoted(quote, data):
        if line.kind in ("list", "duration"):
            for w in _lex(line.label if line.kind == "duration" else line.value, True):
                if w.stem in wanted and len(wanted) < 30 and {_is_used(w.stem, x) for x in _profile(data)} - {None} == {True}:
                    name = next((y.raw for x in _profile(data) for y in _lex(x.text, True) if y.stem == w.stem and y.raw != y.raw.lower()), w.raw)
                    amount = _AMOUNT.fullmatch(line.value)
                    said = f"I have {amount[1]} {'month' if (amount[2] or '')[:1].lower() == 'm' else 'year'}{'' if float(amount[1]) == 1 else 's'} of experience with {name}." if amount else ""
                    if line.kind == "duration" and said not in out:
                        out.append(said)
                    elif line.kind == "list" and name not in used:
                        used.append(name)
            continue
        if line.kind != "prose":
            continue
        number = re.match(r"job (\d+)\b", line.label, re.I)
        over = ends.get(number[1], "present" if int(number[1]) == 1 else "past") != "present" if number else bool(line.around) and not _is_now(line)
        for sentence in (s.strip() for t in _sentences(line.value) for s in t.split(";")):
            if not re.match(r"i\b", sentence, re.I):
                if line.label and not _HIS_DUTIES.fullmatch(line.label) or not (first := _lex(sentence)) or not _does_first(first, 0) or first[0].raw.lower().endswith("ing"):
                    continue
                sentence = f"I {sentence[0].lower()}{sentence[1:]}"
            sentence = sentence.rstrip(" .") + "."
            clauses = _clauses(sentence)
            says = frozenset(s for c in clauses for s in c.says)
            if any(_negatives(c) or _weak(c, frozenset()) or _somebody_else(c.body) for c in clauses) or not wanted & says and (quote is None or _about(q, says)):
                continue  # one thing of several that are asked is enough for a sentence; the whole text is judged below
            if over and not any((v := _first_verb(c.body)) is not None and _is_verb(c.body[v].raw) for c in clauses):
                continue  # "I monitor servers" of a job that is over
            if sentence not in out and not prose_ok(a, sentence, line.text, data, job):  # one line with his phone number must not cost him the others
                out.append(sentence)
    if used and not out:
        out = [f"I have used {', '.join(used[:-1][:5])} and {used[-1]}." if len(used) > 1 else f"I have used {used[0]}."]
    if quote is None and not {w.stem for w in q.words} & _NAME_TOKENS and (named := [s for s in out if wanted & {w.stem for w in _lex(s, True)}]):
        out = named  # asked for a kind of work: a sentence that names such a tool, not one that only implies it ("FastAPI" for scripting)
    if quote is None and len(out) > 3:  # the sentences that name the most of what is asked, in his order
        best = sorted(out, key=lambda s: -len(wanted & _all(_lex(s, True))))[:3]
        out = [s for s in out if s in best]
    text = " ".join(out[:4])
    quote = "\n".join(x.text for x in _profile(data) if x.kind != "value") if quote is None else quote
    return text if text and not supports(a, text, quote, data) and not prose_ok(a, text, quote, data, job) else ""


def is_line(text: str, data: str) -> bool:
    """A whole line of the profile that tells of him, not of a reference or a relative."""
    return bool(_quoted(text, data))


def _mostly(text: str, data: str) -> bool:
    """A short text whose language is not clear: most of its words are the profile's own."""
    words, there = _norm(text).split(), set(_norm(data).split()) | _STOP
    return sum(w in there for w in words) >= 0.7 * len(words)


@lru_cache(maxsize=16)
def _said(data: str) -> frozenset:
    return frozenset(s for x in _profile(data) for c in x.clauses for s in c.says)


def _starts_with(sentence: str, name: str) -> bool:
    return bool(name.strip()) and sentence.casefold().lstrip().startswith(name.casefold().strip())


def _check_wish(sentence: str, own: frozenset, theirs: frozenset, data: str) -> str:
    """What he hopes for or what the job is may use the words of the posting. What he is or has done may not."""
    for i, w in enumerate(_lex(sentence)):
        name = w.stem in _NAME_TOKENS or w.stem.startswith("#") or i and w.raw[:1].isupper() and w.stem not in _SOFT
        if (name or _is_verb(w.raw)) and w.stem not in own | theirs | _SOFT:
            return "The text names something that is in neither the profile nor the posting."
    names = {w.stem for i, w in enumerate(_lex(sentence)) if w.stem in _NAME_TOKENS} - own
    if names and _ABOUT_HIM.search(_WISH.sub(" ", sentence)):
        return "The text claims something the profile does not say."
    for m in _OWN_PART.finditer(sentence):
        words = _lex(m[0])
        if _hard(words) - _SOFT - _stems("skill interest application") and not _told(m[0], data):
            return "The text claims something the profile does not say."
    return ""


def _pairs(words) -> set:
    """(number, what it counts)."""
    out = set()
    for i, w in enumerate(words):
        if w.stem.startswith("#"):
            what = ""
            for x in words[i + 1:i + 5]:
                if x.raw.lower() in _LINK:
                    break
                if x.stem not in _STOP_STEMS:
                    what = x.stem
                    break
            part = i > 1 and words[i - 1].raw.lower() == "of" and words[i - 2].stem.startswith("#") or i > 1 and " ".join(x.raw.lower() for x in words[i - 2:i]) == "up to"
            out.add((w.stem, ("part of " if part else "") + what))   # "1 of 40 services" is not 40 services
    return out


_AND_VERB = re.compile(r"(?:,?\s+and\s+|,\s+)([a-z]+)\s+(\S+)")


@lru_cache(maxsize=4096)
def _told(claim: str, data: str, depth: int = 0) -> bool:
    """Single statements of the profile say all of this claim: one says it whole, or each thing it lists stands in one of its own."""
    if _told_by_one(claim, data):
        return True
    if depth > 2 or len(claim.split()) > 45 or _says_no(claim) or _TOGETHER.search(claim):
        return False
    claim = _AND_VERB.sub(lambda m: m[0] if _stem(m[1].lower()) not in _VERB_STEMS or _stem(m[2].lower()) == _GROUP_OF["peopl"] else f" and I {m[1]} {m[2]}", claim)  # "I build A and maintain B"
    halves = re.split(r",?\s+and\s+(?=(?:also )?(?:i |have |am |hold |cut )|\d+ (?:years?|months?)\b)|,\s+(?=\d+ (?:years?|months?) of\b)", claim, maxsplit=1, flags=re.I)
    if len(halves) == 2:
        first = re.match(r"\W*i (?:have |am |hold )?", claim, re.I)
        second = halves[1] if re.match(r"i\b", halves[1], re.I) else (first[0] if first and halves[1][:1].isdigit() else "I ") + halves[1]
        return _told(halves[0], data, depth + 1) and _told(second, data, depth + 1)
    return any(all(_told(p, data, depth + 1) for p in parts) for parts, _ in _items(claim.rstrip(" .")))


@lru_cache(maxsize=4096)
def _told_by_one(claim: str, data: str) -> bool:
    """One statement of the profile says all of this claim."""
    lines = _profile(data)
    words = _lex(claim)
    if re.match(r"\W*i\s", claim, re.I) and any(_norm(re.sub(r"^\W*i\s+(?:(?:also|have|then)\s+)*", "", claim, flags=re.I)) in x.whole for x in lines if not x.label):
        return True  # the line itself with "I" before it
    hard = frozenset(w.stem for w in words if w.stem not in _SOFT)
    if not hard:
        return True
    negative = any(w.raw.lower() in _NEGATIVE for w in words)
    amounts = _pairs(words)
    title = re.search(r"\bas an? ([^,.;]+)", claim, re.I)
    role = _meaning(title[1]) if title and any(n[1] in _YEARS for n in amounts) else frozenset()
    if role and role < hard and any(role <= c.says and not c.verb for x in lines for c in x.clauses):
        hard -= role  # "3 years of experience as a DevOps Engineer": the title and the total are two lines
    for x in lines:
        for c in x.clauses:
            if not hard <= c.says.union(*(p for p in x.around if p <= hard)) or not hard & c.says or _negatives(c) != negative or _weak(c, _all(words)) or _turned_round(words, c) or not _same_counts(words, c):
                continue
            if not _fits(words, hard, c) or _asked_verb(words, hard) is None and not negative and hard & _NAME_TOKENS and _first_verb(c.body) is not None and not hard & _HELD and not _in_use(hard, c, words):
                continue
            if x.kind == "duration" and _meaning(x.label, True) - _stems("total overall work professional") - hard:
                continue  # "Kubernetes: 3 years" is not "3 years of experience"
            if x.kind == "flag" and x.value[:1].lower() in "nf" or x.kind == "duration" and float(_AMOUNT.fullmatch(x.value)[1]) == 0 and not negative and "#0" not in hard:
                continue  # "Java: 0 years" is no use of Java
            return True
    names = {s for s in hard if s in _NAME_TOKENS or any(x.kind == "list" and _states(frozenset((s,)), True, (), x) for x in lines)}
    only_names = hard == names and not amounts and not negative
    return only_names and all(any(_is_used(n, x) for x in lines) for n in names)
