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

## What the parser expects (slide-style PDFs)
Each question is a slide with the options A-E, followed by a second slide (or the same slide) where the right answer is marked:
text colour change (red / yellow), a tick mark, a lone answer letter, or an option highlighted by a coloured box.
Explanation = the text on the slide(s) after the answer slide, or text below the options on the answer slide.
Hindi text is dropped on purpose (English only).

If a **new PDF has a different layout** (parser reports 0 questions, or many "skipped"), extend `tools/build_tests.py`
(`parse_page`, `detect_answer`, `explanation`). Look at the page first: dump its text lines with colours/fonts using PyMuPDF
`page.get_text("dict")` and render it to an image. Never guess answers; if an answer cannot be read from the PDF, skip that question and say so.

## Rules
- Explanations must come from the PDF. Do **not** invent explanations or answers. If the owner asks for AI-written explanations,
  put them in clearly and tell the owner they are AI-generated and unverified.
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
