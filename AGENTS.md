# Instructions for AI coding assistants (Gemini / Claude / any agent)

This repo is **BankPrep**, a static mock-test website (GitHub Pages). The owner adds new MCQ PDFs over time.
Your usual job: **add new PDFs as new tests**, verify them, and publish. Do not redesign the app unless asked.

## How the site works
- `index.html`, `css/`, `js/` - the app. No build step, no framework.
- `data/index.json` + `data/tests/*.json` - the tests. **One PDF = one test.** These files are generated, never hand-edited.
- `tools/build_tests.py` - converts PDFs to those JSON files (needs `pip3 install pymupdf`).
- `tools/answer_overrides.json` - manual answer corrections (question-text prefix -> letter).
- `update.sh` - runs the converter, commits and pushes. GitHub Pages then redeploys (about 1 minute).
- User history (attempts, answers) is stored per question id (hash of the question text), in the browser and in Firebase if signed in.
  So re-running the build does not erase history. **Do not change how question ids are made.**

## Task: add new PDF(s)
1. The owner keeps PDFs in `~/Downloads/test series GK` (ask where they are if that folder does not exist).
2. Run `python3 tools/build_tests.py` (add `--src "<folder>"` for another folder). Read its report:
   - every PDF should show a sensible number of questions;
   - read the "skipped" notes (no answer key, duplicates, unreadable options).
3. **Verify the new PDF before publishing** (the parser guesses the answer from the slide; it can be wrong):
   - Open `data/tests/<new-id>.json`, pick at least 8 questions spread across the file, and compare each answer with the PDF slide
     (render the page with PyMuPDF: `fitz.open(pdf)[page].get_pixmap()`, and look at it). The slide with the highlighted / ticked option is the truth.
   - For PDFs that include explanations, check that the explanation text mentions the option marked correct.
   - If an answer is wrong, add it to `tools/answer_overrides.json` under the test id and rebuild.
4. Run the site locally (`python3 -m http.server 8000`), open the new test, attempt a few questions, open Solution. Check no console errors.
5. Publish: `./update.sh` (or `git add -A && git commit && git push`). Tell the owner the live link:
   https://acoustic121.github.io/banking-mock-tests/

## AI explanations (for questions the PDF does not explain)
The owner wants every question to have an explanation. `build_tests.py` (and so `./update.sh`) does this automatically:
- PDF explanation present -> used as is. Missing -> a cached AI explanation is used, or a new one is requested from the Gemini API.
- Needs `GEMINI_API_KEY` in the environment or in a git-ignored `.env` file in the repo root (key from https://aistudio.google.com/apikey).
  Never print the key, commit it, or paste it into a file that is committed.
- First time on a new key: run `python3 tools/build_tests.py --ai-limit 5`, read the 5 results in `tools/ai_explanations.json`, then run without the limit.
- Results are cached in `tools/ai_explanations.json` (key `<question id>:<correct option index>`). **Commit this file.** Questions are never re-explained.
- If the API is rate-limited it stops and saves progress; just run the build again later.

**If there is no API key and you are an AI agent that can write text yourself:** run `python3 tools/build_tests.py --list-missing`,
then for each question in `tools/missing_explanations.json` add an entry to `tools/ai_explanations.json`:
`"<key>": {"b": ["bullet 1", "bullet 2", "bullet 3"], "m": "<your model name>", "t": "<YYYY-MM-DD>"}` (2-4 bullets, each under 200 characters,
first bullet = why the marked correct option is right, the rest = useful related facts). Then run `python3 tools/build_tests.py` and publish.
Rules for writing explanations: never contradict the marked correct answer; do not invent numbers, dates or names you are not sure of
(many questions are about 2026 events you may not know - then stick to what the question states plus well-established background).

## Image-only slides (OCR)
Some slides have their question, options or explanation baked into a picture (no selectable text). `build_tests.py` reads those with
the macOS Vision OCR helper `tools/ocr_vision.swift` (compiled automatically on first use, ~1 minute, into `tools/.bin/`; OCR results are
cached in `tools/.cache/`; both folders are git-ignored). OCR needs a Mac with Xcode command-line tools; on other systems image-only slides are skipped
and the build says so.
- Hand-written red/blue pen marks are ignored; ad slides are filtered out; the rupee sign (which OCR misreads as 7, Z or a dot) is repaired by glyph shape.
- Questions read via OCR carry `"ocr": 1` and show an "OCR" chip in the app, because numbers or names can still be misread.
- **After adding a PDF, check for lost questions**: compare the number of questions with the PDF's page count and look at the build's
  "skipped" notes. A PDF with many pages but few questions usually means image-only slides or a new layout.
- Known limit: if a slide marks the answer only by hand-writing (a pen tick), the answer cannot be read and the question is skipped.
  If the printed red answer and a pen note disagree, the printed one is used.

## Folders, duplicates and clean-up (added with the "current affairs" folder)
- PDFs are found recursively. A sub-folder becomes the test's type (`Static GK`); the big `current affairs` folder is split by exam/kind
  (IBPS PO, RRB PO, GA Revision, CA Quiz, ...) in `tag_in_folder()` in `tools/build_tests.py`.
- The same PDF saved twice under different names (identical bytes, e.g. `x (1).pdf`) becomes ONE test; the build says which copy it skipped.
- Two different PDFs whose names give the same id (e.g. `RRB PO-6` and `RRB PO - 6`) get ids `...` and `...-2`; the already published one keeps its id.
- Text clean-up done by the build: channel watermarks (`@PriyaMaam_Testbook`, `JOIN DAILY ...`, `QID: ...`), `Q.` labels, `X / X` bilingual duplicates,
  English leftovers of the Hindi line after the `?`, "Explanation" labels, explanation text that is only a fragment or belongs to the next slide.
  When one of those is dropped the question gets an AI explanation instead.
- A question whose text was cleaned up later keeps its old id (matched by text + answer) so attempt history is not lost. **After any change to the
  parser, compare against the published data: no question may disappear and no answer may change** (see the regression check idea: load the old
  `data/tests/*.json` from git and compare ids and answer indexes).
- When writing AI explanations by hand/agent, the marked answer in the PDF is authoritative: an agent that "knows better" must not rewrite it.
  Check the first bullet of each explanation mentions the marked option (writers contradicted the key in 9 of ~3,800 cases).
- "Testbook one-slide" layout (STATIC GK SET 1): the question slide itself shows the right option as a dark green row (`green_row_answer`), the next
  slide is the explanation, headed `(B) answer` (turned into "Correct answer: ..." by `clean_expl`). Text drawn twice on top of itself is de-duplicated
  in `page_lines`; wrapped two-column (English | Hindi) options are handled by the `relaxed` fallback in `parse_page`; "Topic: ..." / "Energy | ..."
  header lines and "Question 23" labels are dropped. A "Quick revision" table at the end may list more questions than the PDF has slides: only slides count.
- Some slides carry a PRINTED answer (coloured option) and a HAND-DRAWN circle on a different option; the printed one can be wrong (e.g. the 9th
  M.S. Swaminathan Award slide prints option E, the teacher circled C = the real answer). Questions found wrong after checking the web go into
  `tools/answer_overrides.json`, and their explanation into `tools/ai_explanations.json` under the NEW key `<question id>:<new option index>`.

## What the parser expects (slide-style PDFs)
Each question is a slide with the options A-E, followed by a second slide (or the same slide) where the right answer is marked:
text colour change (red / yellow), a tick mark, a lone answer letter, or an option highlighted by a coloured box.
Explanation = the text on the slide(s) after the answer slide, or text below the options on the answer slide.
Hindi text is dropped on purpose (English only).

If a **new PDF has a different layout** (parser reports 0 questions, or many "skipped"), extend `tools/build_tests.py`
(`parse_page`, `detect_answer`, `explanation`). Look at the page first: dump its text lines with colours/fonts using PyMuPDF
`page.get_text("dict")` and render it to an image. Never guess answers; if an answer cannot be read from the PDF, skip that question and say so.

## Rules
- Answers must come from the PDF. Never guess or invent an answer. Explanations: use the PDF's own; AI writes them ONLY where the PDF has none
  (see "AI explanations" above), and they are shown in the app with an "AI-generated" tag.
- Never delete or rewrite existing test files by hand. Never `git push --force`.
- Do not put the PDFs themselves in the repo (copyright); only the extracted JSON.
- Firebase config in `js/firebase-config.js` is public by design; the data is protected by `firestore.rules`. Do not change the rules unless asked.
- Commit messages: short and factual, e.g. `Add tests: <pdf names>`.

## New computer setup (one time)
```bash
git clone https://github.com/acoustic121/banking-mock-tests
cd banking-mock-tests
pip3 install pymupdf
gh auth login        # or sign in to git another way, so pushing works
```
