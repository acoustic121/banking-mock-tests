# BankPrep Mock Tests

A Testbook-style mock-test dashboard for banking exam practice (SBI / IBPS / RRB Clerk etc.), built from slide-style MCQ PDFs.

- One PDF = one test, listed by the PDF's name, with **Start Now**, **Resume**, **Solution**, **Analysis** and **Reattempt**
- **Unlimited attempts** - every attempt keeps your answers, score, time and per-question time
- "Last attempted on 30 Dec" on every card; attempt history per test
- Solutions show the correct answer plus the short explanation from the PDF (where the PDF has one)
- Mark for review, palette, keyboard shortcuts, auto-save/resume, mobile friendly
- Marking scheme is adjustable in **Settings** (default +1 / -0.25)
- Where a PDF has no explanation, an **AI-written** one is added (tagged "AI-generated - verify"); see below
- English only (Hindi lines in the PDFs are dropped)

## Using it

Open the GitHub Pages link of this repository. Locally:

```bash
python3 -m http.server 8000     # then open http://localhost:8000
```

## Adding new PDFs

1. Put the PDFs in `~/Downloads/test series GK` (or any folder).
2. Run:
   ```bash
   ./update.sh                          # default folder
   ./update.sh --src "/path/to/folder"  # another folder
   ```
   This re-reads every PDF, rebuilds `data/`, commits and pushes. Needs `pip3 install pymupdf` once.
3. Wait about a minute; the new tests appear on the site. Your history is kept (answers are stored per question).

Slides whose text is baked into an image are read with the built-in macOS OCR (Mac only; the questions get an "OCR" chip in the app).
The parser reads the answer from each slide (red/yellow highlight, tick mark, or answer letter) and the explanation from the slide(s) after it.
Questions whose answer cannot be found are skipped and listed by `build_tests.py`.
If a PDF has a wrong answer detected, add it to `tools/answer_overrides.json` (question text prefix -> correct letter) and run `./update.sh`.

## AI explanations for PDFs that have none

`./update.sh` (via `tools/build_tests.py`) asks the Gemini API to write a short explanation for every question the PDF does not explain.
They are cached in `tools/ai_explanations.json` (commit it) so each question is explained only once, and they are tagged in the app.

1. Get a free key at https://aistudio.google.com/apikey
2. In the repo folder create a file named `.env` containing one line: `GEMINI_API_KEY=your-key-here` (the file is git-ignored; never commit it).
3. First try: `python3 tools/build_tests.py --ai-limit 5` and read the results in the app. Then run `./update.sh`.

Options: `--no-ai` skips the AI step; `--ai-limit N` caps new explanations per run; `GEMINI_MODEL=...` forces a model.
AI explanations are a study aid, not a source of truth - the model may not know 2026 events. The correct answer always comes from the PDF.

## History storage

By default history is saved **in the browser** (Settings has Export/Import backup).
To sync across phone and laptop, turn on Google sign-in with Firebase (free):

1. https://console.firebase.google.com -> **Add project**.
2. **Build -> Authentication -> Get started -> Sign-in method** -> enable **Google**.
3. **Authentication -> Settings -> Authorized domains** -> add `<your-github-username>.github.io`.
4. **Build -> Firestore Database -> Create database**, then open the **Rules** tab, paste the contents of `firestore.rules`, and **Publish**.
5. **Project settings -> Your apps -> Web (</>)** -> register the app and copy the `firebaseConfig` values into `js/firebase-config.js`.
6. Run `./update.sh` (or commit and push). Open the site -> Settings -> **Sign in with Google**.

The Firebase config values are not secret; access is protected by the Firestore rules (each user can only read and write their own data).

## Layout

```
index.html, css/, js/        the app (no build step)
data/index.json              list of tests shown on the dashboard
data/tests/*.json            questions, answers, explanations per test
tools/build_tests.py         PDF -> JSON converter
tools/answer_overrides.json  manual answer corrections
tools/ai_explain.py          AI explanation step;  tools/ai_explanations.json = its cache
update.sh                    rebuild + publish
firestore.rules              security rules for optional sync
```
