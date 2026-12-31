"""How many form questions are answered, asked or answered wrongly, for any checkout of the backend.

  python tools/answer_coverage.py [--root BACKEND] [--sets confusing,ordinary,corpus,rules,meaning,same] [--out result.json]

--root lets an exported older commit be measured with today's questions. Sets:
  confusing  210 confusing questions through the four production entry points (tests/test_confusing_questions.py)
  ordinary   the lists of tests/test_master_coverage.py, through the phone and career entry points
  corpus     the 344 positive and 302 look-alike pairs of tests/test_same_question_corpus.py
  rules      tests/test_question_canonical.py and tests/test_question_equivalence.py
  meaning    question_meaning alone: the stored answer of each question, or the words nobody understood
  same       question_meaning.same_question alone: rewordings and look-alikes of tests/fixtures/same_meaning_pairs.txt
Everything is synthetic. No network, no real profile, no language model. Sets that need a browser are not here."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
RETYPED = {"How soon can you join?": "30 days"}  # the contract changes this expected value with step 4; "30" alone has no unit
SETS = ("confusing", "ordinary", "corpus", "rules", "meaning", "same")


def _isolate(root: Path, work: Path) -> dict:
    """The environment of a run that can reach neither the owner's files nor a key."""
    (work / "profile.yaml").write_text((root / "profile.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for name in ("secrets", "runs"):
        (work / name).mkdir(exist_ok=True)
    env = {"JOBHUB_PROFILE": str(work / "profile.yaml"), "JOBHUB_SECRETS_DIR": str(work / "secrets"), "JOBHUB_RUNS_DIR": str(work / "runs"),
           "JOBHUB_DB": str(work / "hub.db"), "JOBHUB_SMART_STORE": str(work / "store"), "JOBHUB_SMART_ANSWERS": "0",
           "JOBHUB_SCHEDULER": "0", "JOBHUB_CAREEROPS": "0", "PYTHONIOENCODING": "utf-8"}
    os.environ.update(env)
    return env


def confusing(work: Path) -> dict:
    import test_confusing_questions as t
    (work / "confusing").mkdir()
    found = t.collect(work / "confusing")
    out = {}
    for name, modes in (("no_ai", ("off", "broken")), ("careless_ai", ("lie", "wrapped", "outside")), ("all", t.MODES)):
        rows, n = {}, Counter()
        for case in t.CASES:
            seen = {(v[0], str(v[1])) for (i, _, m), v in found.items() if i == case["id"] and m in modes}
            if seen:
                kinds = {v for v, _ in seen}
                rows[case["id"]] = "wrong" if "wrong" in kinds else "correct" if "correct" in kinds else "asked"
                n[rows[case["id"]]] += 1
        out[name] = {**n, "tried": len(rows), "wrong_ids": [i for i, v in rows.items() if v == "wrong"]}
    stored = [c for c in t.CASES if c["ok"]]
    out["stored_but_asked"] = [f"{c['id']} {c['question']}" for c in stored
                               if not any(i == c["id"] and v[0] == "correct" for (i, *_), v in found.items())]
    out["per_entry"] = {e: dict(Counter(v[0] for (_, entry, _), v in found.items() if entry == e)) for e in ("career", "plain", "naukri", "phone")}
    return out


def _generated(t, mp, work):
    """The complete synthetic profile with its generated Master Profile, as the fixture of test_master_coverage makes it."""
    mp.setattr(t.core, "DB_PATH", work / "ordinary.db")
    mp.setattr(t.llm, "available", lambda *a: (True, ""))
    mp.setattr(t.mpq, "_read_resume_safe", lambda *_: "")
    mp.setattr(t.llm, "chat_json", lambda *a, **k: {"master_prompt": "## Summary\nPlatform engineer.", "missing_items": []})
    profile = t._profile()
    profile["applicant"]["master_prompt"] = t.mpq.generate_master_prompt(profile, brief=t.BRIEF, resume_text=t.RESUME, cfg={})["master_prompt"]
    return profile


def ordinary(work: Path) -> dict:
    import pytest
    import test_master_coverage as t
    out = {}
    with pytest.MonkeyPatch.context() as mp:
        profile = _generated(t, mp, work)
        for mode in ("stand_in", "no_ai"):
            mp.setattr(t.llm, "available", lambda *a, on=mode == "stand_in": (on, ""))
            mp.setattr(t.llm, "chat_json", t._stand_in)
            for name, rows in (("FACTS", t.FACTS), ("OPEN", [(q, [], None) for q in t.OPEN]), ("LATER", t.LATER),
                               ("OWNER", [(q, o, "") for q, o in t.OWNER])):
                got = t._ask(profile, [(q, o) for q, o, _ in rows])
                answered = [(q, want, a["answer"]) for (q, _, want), a in zip(rows, got) if a["status"] == "answered"]
                out[f"{name}/{mode}"] = {
                    "tried": len(rows), "answered": len(answered),
                    "wrong": [f"{q} -> {a} (expected {want or 'the owner'})" for q, want, a in answered if want is not None and a != want],
                    "asked": [q for (q, *_), a in zip(rows, got) if a["status"] != "answered"]}
    return out


def _pytest(root: Path, env: dict, *files) -> str:
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", *files], cwd=root, capture_output=True,
                         text=True, encoding="utf-8", env={**os.environ, **env, "PYTHONPATH": "."})
    return run.stdout + run.stderr


def corpus(root: Path, env: dict) -> dict:
    text = _pytest(root, env, "tests/test_same_question_corpus.py")
    out = {"result": text.strip().splitlines()[-1]}
    for mode, right, total in re.findall(r"RECALL (\w[\w ]*?)\s+(\d+)/(\d+) by type", text):
        out[f"correct/{mode}"] = [int(right), int(total)]
    for mode, n, ids in re.findall(r"WRONG VALUE on a positive, (\w+): (\d+) ?(.*)", text):
        out[f"wrong_value/{mode}"] = [int(n), ids.split()]
    for mode, bad, total, what in re.findall(r"FALSE MATCHES (\w[\w ]*?)\s+(\d+)/(\d+): (.*)", text):
        out[f"false_match/{mode}"] = [int(bad), int(total), what]
    return out


def rules(root: Path, env: dict) -> dict:
    return {f: _pytest(root, env, f"tests/{f}").strip().splitlines()[-1] for f in ("test_question_canonical.py", "test_question_equivalence.py")}


def meaning(work: Path) -> dict:
    import pytest
    import test_confusing_questions as t
    import test_master_coverage as m
    from career_apply_fields import facts
    from question_meaning import understand
    out = {}
    with pytest.MonkeyPatch.context() as mp:
        profile = _generated(m, mp, work)
        lists = [("confusing", [(c["id"], t.field(c), t.job_of(c), facts(t.profile_for(c.get("profile", ""))), c) for c in t.CASES])]
        for name, rows in (("FACTS", m.FACTS), ("LATER", m.LATER), ("OWNER", [(q, o, "") for q, o in m.OWNER])):
            job = {"company": "Fabrikam", "location": "Pune, India", "source": "linkedin", "title": "Platform Engineer"}
            lists.append((name, [(name, t.field({"question": q, "options": o}), job, facts(profile), want) for q, o, want in rows]))
        for name, rows in lists:
            n, wrong, asked = Counter(), [], []
            for key, d, job, F, want in rows:
                value = t.stored_answer(d, F, job)
                asks = understand(d, job)
                if name == "confusing":
                    kind = {"safe_stop": "asked"}.get(v := t.verdict({**want, "must": False}, value), v)
                    expected = bool(want["ok"])
                else:
                    kind = "asked" if value is None else "correct" if want is None or value == RETYPED.get(d["label"], want) else "wrong"
                    expected = bool(want)
                n[kind] += 1
                if kind == "wrong":
                    wrong.append(f"{key} {d['label']} -> {value}")
                elif kind == "asked" and expected:
                    asked.append(f"{key} {d['label']} | topic {asks.topic or '-'} | shape {asks.shape} | left over: {' '.join(asks.rest) or '-'}")
            out[name] = {**n, "tried": len(rows), "wrong_list": wrong, "stored_but_asked": asked}
    return out


def same(work: Path) -> dict:
    """Of the look-alikes no pair may be "same", of the rewordings none "different"."""
    import test_same_meaning as t
    out = {part: dict(Counter(t.same_question(*pair, t.ACME) for pair in pairs)) for part, pairs in t.PAIRS.items()}
    for part in ("positive", "negative"):
        out[f"corpus {part}"] = dict(Counter(t.same_question(*t._corpus(c)) for c in t.CORPUS[part]))
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, default=HERE)
    p.add_argument("--sets", default=",".join(SETS))
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    root = a.root.resolve()
    sys.path[:0] = [str(root / "hub"), str(root / "tests"), str(HERE / "tests")]
    out = {"root": str(root)}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        env = _isolate(root, work)
        for name in a.sets.split(","):
            if name == "meaning" and not (root / "hub" / "question_meaning.py").exists():
                continue
            out[name] = {"confusing": confusing, "ordinary": ordinary, "meaning": meaning, "same": same}[name](work) if name not in ("corpus", "rules") \
                else {"corpus": corpus, "rules": rules}[name](root, env)
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
