"""Guards for /apply's tracker recording step (Step 6b).

The step is part of the /apply markdown spec (the spec IS the
implementation), so these tests pin the invariants that would break
silently. Assertions are scoped to the section they belong to, following
the pattern in test_upskill_skill.py: a whole-file `assertIn` for a word
as common as `drafted` passes on any unrelated mention and guards nothing.

The CSV header is the one rule most easily lost: it must stay
byte-identical to /outcome's, which is the entire reason for reusing it.
How each reader treats `drafted` is pinned per reader below, because the
right answer differs between them.
"""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.application_history import History

try:
    import yaml  # noqa: F401 - only probing availability for the lint integration test
    _HAVE_YAML = True
except ImportError:
    _HAVE_YAML = False

REPO = Path(__file__).resolve().parent.parent
COMMANDS = REPO / ".claude" / "commands"
APPLY = COMMANDS / "apply.md"
OUTCOME = COMMANDS / "outcome.md"
GMAIL_SYNC = COMMANDS / "gmail-sync.md"
HTML_REPORT = COMMANDS / "html-report.md"
INTERVIEW = COMMANDS / "interview.md"
NOTION_SYNC = COMMANDS / "notion-sync.md"
SKILL = REPO / ".claude" / "skills" / "job-application-assistant" / "SKILL.md"
SCRAPER = REPO / ".claude" / "skills" / "job-scraper" / "SKILL.md"
DOCS_README = REPO / "documents" / "README.md"

TRACKER_HEADER = (
    "date,company,sector,role,role_type,channel,status,contact_person,"
    "fit_rating,notes,cv_file,cover_letter_file,source,deadline"
)


def section(path, heading):
    """The body of one markdown section, up to the next heading of any depth."""
    text = path.read_text(encoding="utf-8")
    start = text.index(heading) + len(heading)
    rest = text[start:]
    end = re.search(r"^#{1,4} ", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


class ApplyRecordsApplication(unittest.TestCase):
    """/apply Step 6b writes the row that six other commands read."""

    def setUp(self):
        self.step_6b = section(APPLY, "### Step 6b: Record the Application")

    def test_step_writes_a_drafted_row_with_both_document_paths(self):
        for fragment in (
            "| `status` | `drafted` |",
            '| `cv_file`, `cover_letter_file` | the two paths listed under "Files Created"',
        ):
            self.assertIn(
                fragment,
                self.step_6b,
                f"Step 6b's column table lost {fragment!r} - the row it writes would "
                "no longer identify itself as a draft or point at the documents",
            )

    def test_tracker_header_matches_outcome(self):
        """Byte-identical, or the two commands create incompatible CSVs.

        The exact-equality loop below is load-bearing, not decoration. `assertIn`
        on its own cannot see an *additive* drift: a 13-column header is a
        substring of a 14-column one, so appending a column to `/apply` and
        forgetting `/outcome` passed this test cleanly until the loop was added.

        It is also what makes the constant-only assertions in this class mean
        anything: they reason about TRACKER_HEADER, and this is the test that
        anchors TRACKER_HEADER to what both spec files actually say.
        """
        self.assertIn(TRACKER_HEADER, OUTCOME.read_text(encoding="utf-8"))
        self.assertIn(
            TRACKER_HEADER,
            self.step_6b,
            "Step 6b's header drifted from outcome.md's - whichever command ran "
            "first would decide the schema",
        )
        for name, text in (("outcome.md", OUTCOME.read_text(encoding="utf-8")),
                           ("apply.md Step 6b", self.step_6b)):
            header = next(
                (ln.strip() for ln in text.splitlines() if ln.strip().startswith("date,company,")),
                None,
            )
            self.assertEqual(
                header,
                TRACKER_HEADER,
                f"{name}'s header line is not exactly the canonical header - a column "
                "appended to one file and not the other leaves both containing the "
                "shorter header as a substring, which assertIn alone cannot catch",
            )

    def test_tracker_header_ends_with_deadline(self):
        """/apply appends rows with one field per header column, so inserting
        `deadline` anywhere but the end shifts every value in every existing
        row by one position."""
        self.assertTrue(
            TRACKER_HEADER.endswith(",deadline"),
            "deadline must be the last column - a mid-header insert shifts every "
            "existing row's values by one position",
        )

    def test_migration_appends_the_headers_own_last_column(self):
        """An actual write adds the missing column without shifting old cells."""
        last_column = TRACKER_HEADER.rsplit(",", 1)[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old_header = TRACKER_HEADER.rsplit(",", 1)[0] + ",future_column"
            old_values = ["2026-01-01", "Prior", "tech", "Engineer", "full_time", "online",
                          "applied", "", "80", "original", "cv/old.tex", "cover/old.tex", "https://example.com/old", "retain"]
            (root / "job_search_tracker.csv").write_text(old_header + "\n" + ",".join(old_values) + "\n", encoding="utf-8")
            history = History(root)
            item = history.allocate("New", "Engineer", "https://example.com/new")
            history.record(item["application_id"], {"date": "2026-12-10", "deadline": "2026-12-20"})
            fields, rows = history.read_tracker()
            self.assertEqual(old_header.split(","), fields[:len(old_values)])
            self.assertEqual(last_column, fields[len(old_values)])
            self.assertEqual(old_values, [rows[0][field] for field in old_header.split(",")])
            self.assertEqual("", rows[0][last_column])
            self.assertEqual("2026-12-20", rows[1][last_column])

    def test_step_runs_before_the_optional_offer_that_ends_the_turn(self):
        """The optional application-form offer asks the user a question.

        Anything after it only runs if the user answers, so recording the
        application there would reproduce the bug this step fixes.
        """
        text = APPLY.read_text(encoding="utf-8")
        self.assertLess(
            text.index("### Step 6b: Record the Application"),
            text.index("### Application-Form Fields"),
            "Step 6b moved after the optional-artifact offer, which ends the turn "
            "on a question - the tracker row would be skipped whenever the user "
            "never answers",
        )

    def test_matched_row_is_never_moved_backwards(self):
        self.assertIn(
            "never move it backwards",
            self.step_6b,
            "Step 6b lost the rule protecting a submitted row - re-running /apply "
            "to refresh a CV would reset a live interview back to drafted",
        )

    def test_redraft_marker_is_undated(self):
        """/outcome reads the latest dated note as the last activity."""
        self.assertIn(
            "undated `redrafted` marker",
            self.step_6b,
            "a dated redraft marker resets /outcome's days-quiet clock, hiding a "
            "genuinely quiet application from the follow-up offer",
        )

    def test_seen_jobs_is_left_alone(self):
        self.assertIn(
            "Do not modify `job_scraper/seen_jobs.json`",
            self.step_6b,
            "drafting is not applying, and that file has no honest value for either",
        )

    def test_skill_defers_to_apply_rather_than_restating(self):
        """/scrape Step 5 routes into the skill, bypassing /apply entirely."""
        step_3b = section(SKILL, "### Step 3b: Record the Application")
        self.assertIn(
            "`/apply` Step 6b",
            step_3b,
            "the skill's recording step no longer points at the canonical rule, so "
            "the two copies can drift",
        )


class DraftedMeansDraftedToEveryReader(unittest.TestCase):
    """`drafted` is non-final, so readers that mean *submitted* must say so.

    Each of these defines its set by exclusion from the final statuses, so
    a new non-final value joins them all silently. The one exception is
    /gmail-sync, which must keep searching for drafted rows: the user
    submitting by hand and not running /outcome is the failure #269 is
    about, and an employer reply is how it gets caught.
    """

    CASES = [
        (HTML_REPORT, None, "`drafted` → **Drafted**",
         "a status with no bucket is dropped from every statistic"),
        (HTML_REPORT, "## Step 2: Compute Summary Stats",
         "excluded from every statistic below",
         "the headline count would include applications that were never sent"),
        (OUTCOME, "## Step 2b: Follow-Up Branch", "neither final nor `drafted`",
         "it would chase an employer who received nothing"),
        (OUTCOME, "## Step 4: Update the Tracker",
         "overwrite its `date` column with the actual submission date",
         "the drafting date would be reported as the application date"),
        (GMAIL_SYNC, None, "`drafted` rows stay in this set",
         "excluding them discards the row that identifies a submitted-but-"
         "unrecorded application, which is the recovery #269 asks for"),
        (GMAIL_SYNC, "## Step 5", "`drafted` -> `applied`, otherwise",
         "the acknowledgement is the one email that proves a hand-submitted "
         "application was sent; classified as noise, the recovery never fires"),
        (GMAIL_SYNC, "### Step 7a", "also set `date` to the email's date",
         "the row would keep the drafting date after being proved submitted"),
        (GMAIL_SYNC, "## Step 9: Staleness Check", "Skip `drafted` rows here",
         "an unsent draft reported as a forgotten application"),
        (NOTION_SYNC, None, "omit when the status is `drafted`",
         "an 'Applied on' date for a job never applied to"),
        (NOTION_SYNC, None, "not yet submitted",
         "page bodies are write-once, so calling drafts 'submitted documents' "
         "is permanent even after /outcome records the real submission"),
        (SCRAPER, None, "do not add a second row",
         "/scrape would duplicate the row Step 3b just wrote"),
        (APPLY, "### Step 6b: Record the Application", "bare number, 0-100",
         "/upskill divides by fit_rating, so `72/100` or a verdict word breaks it"),
        (APPLY, "### Step 6b: Record the Application", "append a new row",
         "re-applying after a rejection would overwrite the old application"),
    ]

    def test_every_reader_handles_drafted(self):
        for path, heading, needle, why in self.CASES:
            with self.subTest(file=path.name, rule=needle):
                haystack = section(path, heading) if heading else path.read_text(encoding="utf-8")
                self.assertIn(needle, haystack, why)

    @unittest.skipUnless(
        _HAVE_YAML,
        "PyYAML not installed (the CI Python-test job omits it; the lint job runs lint_skills.py directly)",
    )
    def test_lint_skills_passes(self):
        result = subprocess.run(
            [sys.executable, str(REPO / "tools" / "lint_skills.py")],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, f"lint_skills.py failed:\n{result.stdout}{result.stderr}")


class ApplyArchivesThePosting(unittest.TestCase):
    """Step 6b must also write the posting text it is holding to the archive."""

    CASES = [
        (APPLY, "## Step 0: Parse Input",
         "full posting text verbatim",
         "by Step 6b the model may hold only a summary, so the archive gets a "
         "paraphrase - what /outcome Step 3.2 forbids"),
        (APPLY, "### Step 6b: Record the Application",
         "`<archive_dir>/job_posting.md`",
         "the one moment /apply provably holds the posting is spent again, and "
         "a pasted posting has no recovery path at all"),
        (APPLY, "### Step 6b: Record the Application",
         "never a fresh fetch",
         "a model that no longer holds the text would re-fetch to comply, the "
         "dead-URL path this whole item exists to avoid"),
        (APPLY, "### Step 6b: Record the Application",
         "`application_id` allocated in Step 2",
         "the derivation is no longer pinned to /outcome's, so a later edit to "
         "either can silently orphan the archive"),
        (OUTCOME, "## Step 1: Load State and Identify the Application",
         "4. Resolve the exact attempt's",
         "apply.md item 7 defers its folder derivation to /outcome Step 1.4 by "
         "number; renumbering Step 1 leaves that citation dangling"),
        (APPLY, "### Step 6b: Record the Application",
         "Same-byte retries succeed without rewriting",
         "re-running /apply to refresh a CV would overwrite the posting that "
         "was actually applied against"),
        (APPLY, "### Step 6b: Record the Application",
         "A new attempt has its own archive",
         "a re-application must not silently retain the previous attempt's posting"),
        (APPLY, "### Step 6b: Record the Application",
         "State any conflict or missing snapshot",
         "the skip discards the current posting silently, and /interview preps "
         "against the earlier application's posting"),
        (APPLY, "### Step 6b: Record the Application",
         "never reconstruct it from memory",
         "a model that reached Step 6b without the text could satisfy none of "
         "item 7's constraints, and would write a remembered posting instead"),
        (SKILL, "### Step 1: Research & Evaluate Fit",
         "full posting text verbatim",
         "the /scrape path never runs /apply Step 0, so nothing stops it "
         "compressing the posting before Step 3b archives it"),
        (SKILL, "### Step 3b: Record the Application",
         "same posting archive",
         "the /scrape path reaches Step 3b without running /apply, and its "
         "closed enumeration of Step 6b's rules would omit the archive write"),
        (OUTCOME, "## Step 3: Archive the Application Materials",
         "if it already exists, leave it",
         "/outcome would overwrite /apply's archived posting with a re-fetch, "
         "the dead-URL branch the /apply write exists to avoid"),
    ]

    def test_posting_is_archived_where_every_reader_looks(self):
        for path, heading, needle, why in self.CASES:
            with self.subTest(file=path.name, rule=needle):
                self.assertIn(needle, section(path, heading), why)


class DeadlineSurvivesEveryWrite(unittest.TestCase):
    """#319: the deadline is carried through the whole pipeline and never dropped.

    The header migration must be header-line-only (inserting it mid-column
    shifts every value of every existing row), and every path that rewrites
    a tracker row (/outcome Step 4, /gmail-sync Step 7a) must preserve
    fields it does not parse - the deadline is the first such field.
    """

    CASES = [
        (APPLY, "### Step 6b: Record the Application", "helper appends missing standard columns",
         "a mid-header insert shifts every existing row's values by one position"),
        (OUTCOME, "## Step 1: Load State and Identify the Application",
         "helper appends missing columns",
         "the two commands must migrate identically, or whichever runs first sets the schema"),
        (APPLY, "## Step 0: Parse Input", "application deadline",
         "Step 6b's value is supposed to come from Step 0's extraction, so the extraction "
         "must be stated where the posting text is still held in full"),
        (APPLY, "### Step 6b: Record the Application", "Never guess one",
         "the deadline must stay empty when the posting states none - a guessed date is "
         "the urgency clock firing on a date nobody set"),
        (APPLY, "### Step 6b: Record the Application", "leave an existing deadline alone",
         "absence is not a correction: a run that extracted no deadline must not blank "
         "the one /apply already wrote"),
        (OUTCOME, "## Step 1: Load State and Identify the Application", "Deadline urgency",
         "a drafted row has nothing applied so the quiet clock must not run on it - the "
         "deadline is the only clock that applies, and it must not be omitted"),
        (OUTCOME, "## Step 1: Load State and Identify the Application", "never chased",
         "surfacing the deadline must not drag drafted rows into the follow-up offer"),
        (OUTCOME, "## Step 4: Update the Tracker", "every other field of the row",
         "a status update that rewrites the row would blank the deadline column"),
        (GMAIL_SYNC, "### Step 7a: Write Approved Updates", "preserve every other field",
         "the sync path rewrites the row too - it must carry the same preservation rule"),
        (NOTION_SYNC, None, "**Deadline precedence: the tracker wins too**",
         "the tracker's deadline (written from the posting the application was actually "
         "built on) must override the scraper's stored value"),
        (NOTION_SYNC, None, "tracker `deadline` column",
         "the Deadine property must name the tracker column as its source"),
        (SKILL, "### Step 3b: Record the Application", "`deadline` is the application deadline",
         "the /scrape path reaches Step 3b without running /apply Step 0, so it must "
         "still be told what the field is and where it comes from"),
        # The two properties the migration has to hold. Both are stated in the
        # prose of either file and neither was pinned, so either could be edited
        # away with a green suite - turning an agreed header-line append into a
        # row rewrite, which is a different and far riskier change.
        (APPLY, "### Step 6b: Record the Application", "preserves row order, existing cells and unknown columns",
         "atomic CSV reserialization must not alter unrelated values"),
        (OUTCOME, "## Step 1: Load State and Identify the Application", "preserving existing row order, cell values and unknown columns",
         "the status writer must use the same additive CSV contract"),
        (APPLY, "### Step 6b: Record the Application", "read as an empty deadline",
         "rows written before the migration have no fourteenth field; if that is not "
         "stated, a reader may treat the short row as malformed and drop it"),
        (OUTCOME, "## Step 1: Load State and Identify the Application",
         "read as an empty deadline",
         "same rule, stated in both files"),
        (OUTCOME, "## Step 1: Load State and Identify the Application",
         "Do not edit the header manually or migrate other rows",
         "legacy adoption must remain explicit and scoped to one selected row"),
        (NOTION_SYNC, None, "never reconcile the two by picking the earlier or later date",
         "the tracker-wins rule says which source to prefer but does not forbid the "
         "plausible-looking min() of the two, which syncs a date the user never "
         "applied against"),
    ]

    def test_deadline_survives_every_write(self):
        for path, heading, needle, why in self.CASES:
            with self.subTest(file=path.name, rule=needle):
                haystack = section(path, heading) if heading else path.read_text(encoding="utf-8")
                self.assertIn(needle, haystack, why)


class ExactPathsFindOneAttemptsDocuments(unittest.TestCase):
    """Keep the wrong-document and custom-template regressions with exact paths.

    Company/role globs were insufficient for repeated applications. The helper
    now allocates filenames per attempt, and both readers must use those paths.
    """

    COMPANY = "Acme"
    ROLES = ("Data Scientist", "ML Engineer", "ML Engineer II")

    CASES = [
        (OUTCOME, "## Step 3: Archive the Application Materials",
         "exact tracker `cv_file`/`cover_letter_file` paths",
         "the archive locator must derive the stem by the one documented rule, "
         "not invent a second derivation that drifts from it"),
        (OUTCOME, "## Step 3: Archive the Application Materials",
         "Never select files with company/role globs",
         "without the prohibition the next edit relaxes the glob when it finds "
         "no match, which is exactly the wrong-file-recorded-as-submitted case"),
        (INTERVIEW, "## Step 1: Load the Application Context",
         "exact tracker `cv_file` and `cover_letter_file` paths",
         "interview's fallback must resolve the same stem /apply wrote"),
        (INTERVIEW, "## Step 1: Load the Application Context",
         "never use company/role globs",
         "prep built from the sibling role's CV is a live-conversation failure"),
    ]

    def test_both_readers_require_the_exact_tracker_paths(self):
        for path, heading, needle, why in self.CASES:
            with self.subTest(file=path.name, rule=needle):
                self.assertIn(needle, section(path, heading), why)

    def test_the_tracker_path_selects_the_row_s_own_role(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history = History(root)
            for role in self.ROLES:
                item = history.allocate(self.COMPANY, role)
                cv = root / (item["cv_stem"] + ".tex")
                cv.parent.mkdir(exist_ok=True)
                cv.write_text(role, encoding="utf-8")
                result = history.record(item["application_id"], {"cv_file": cv.relative_to(root).as_posix()})
                self.assertEqual(role, (root / result["row"]["cv_file"]).read_text(encoding="utf-8"))
            rows = history.read_tracker()[1]
            self.assertEqual(len(self.ROLES), len({row["cv_file"] for row in rows}))

    def test_the_exact_path_preserves_a_non_tex_template(self):
        """`/add-template` makes `.typ` a real output; a hardcoded `.tex` misses it."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history = History(root)
            item = history.allocate(self.COMPANY, self.ROLES[0])
            cv = root / (item["cv_stem"] + ".typ")
            cv.parent.mkdir()
            cv.write_text("custom template source", encoding="utf-8")
            result = history.archive(item["application_id"], "cv", cv)
            self.assertTrue(result["path"].endswith("/cv_draft.typ"))
            self.assertEqual(cv.read_bytes(), (root / result["path"]).read_bytes())


class ArchiveNameIsOnePathComponent(unittest.TestCase):
    """`<company>_<role>` must derive a single path component.

    `Novo Nordisk A/S` used to derive `novo_nordisk_a/s_<role>/`: every
    command that *derives* the path agrees and keeps working, while the
    two that *enumerate* `documents/applications/*/` (/setup Path A,
    /html-report's glob) silently skip the nested archive. The character
    rule lives in one place - documents/README.md's Subfolder naming
    block - and the derivation sites cite it rather than restating it
    (jakob1379/ai-job-search#22).
    """

    CASES = [
        (DOCS_README, "## applications/",
         "not a letter, digit or underscore are dropped",
         "the character rule is stated nowhere else; without it the naming "
         "convention leaves `/` untouched and the archive nests"),
        (DOCS_README, "## applications/",
         "single path component",
         "the sentence that says why the rule exists; without it the next "
         "edit simplifies the rule back to spaces-only"),
        (OUTCOME, "## Step 1: Load State and Identify the Application",
         "exact attempt's `application_id` and `archive_dir`",
         "Step 1.4 is the derivation every other writer cites; paraphrasing "
         "the rule here is how the two copies drifted apart originally"),
        (APPLY, "### Requirement coverage (both documents)",
         "allocated `<document_key>`",
         "CV and cover-letter filenames use the same unsanitised values; a "
         "`/` there sends the draft to a path lualatex never writes a PDF "
         "back to, and the Step 4 compile check fails on a phantom path"),
        (SKILL, "### Step 2: Tailor CV",
         "`/apply` Step 2's allocation",
         "the /scrape path writes its documents before Step 3b consults /apply, "
         "so /apply's filename rule cannot protect it"),
        (GMAIL_SYNC, "## Step 2: Load State",
         "exact `application_id`, `archive_dir`, and row token",
         "gmail-sync both locates and creates archives; its old spaces-only "
         "paraphrase would split state across two folders"),
        (INTERVIEW, "## Step 1: Load the Application Context",
         "returned `archive_dir`",
         "interview must read the same archive /apply and /outcome wrote"),
        (INTERVIEW, "### 6. Logistics",
         "archive folder resolved in Step 1",
         "interview must reuse its canonical read path when writing the prep pack"),
        (NOTION_SYNC, "## Step 5: Write the Detail Page",
         "exact validated `archive_dir`",
         "notion-sync otherwise reports that the sanitized local archive is absent"),
        (DOCS_README, "## applications/",
         "If the derived name is empty",
         "dropping untrusted punctuation can produce no component at all, which "
         "would write files directly under documents/applications"),
    ]

    def test_the_rule_has_one_home_and_every_deriver_cites_it(self):
        for path, heading, needle, why in self.CASES:
            with self.subTest(file=path.name, rule=needle):
                self.assertIn(needle, section(path, heading), why)

    @staticmethod
    def derive(company, role):
        """The Subfolder naming rule, executed exactly as documented:
        lowercase, underscores for spaces, drop every character that is
        not a letter/digit/underscore, collapse runs, trim the ends.
        (\\w is Unicode in Python 3, so Danish letters survive.)"""
        name = f"{company}_{role}".lower().replace(" ", "_")
        name = re.sub(r"[^\w]", "", name)
        name = re.sub(r"_+", "_", name).strip("_")
        return name or None

    DERIVATIONS = [
        ("Novo Nordisk A/S", "Data Scientist", "novo_nordisk_as_data_scientist"),
        ("Acme", "Data Scientist / ML Engineer", "acme_data_scientist_ml_engineer"),
        ("Ørsted A/S", "ML Engineer", "ørsted_as_ml_engineer"),
        # company/role reach the derivation from untrusted posting text
        # (apply.md Step 0), so `..` must not survive either
        ("../..", "Data Scientist", "data_scientist"),
        ("../..", "///", None),
    ]

    def test_documented_rule_yields_a_single_path_component(self):
        for company, role, expected in self.DERIVATIONS:
            with self.subTest(company=company, role=role):
                name = self.derive(company, role)
                self.assertEqual(name, expected)
                if name is None:
                    continue
                self.assertNotIn("/", name)
                self.assertNotIn("..", name)


if __name__ == "__main__":
    unittest.main()
