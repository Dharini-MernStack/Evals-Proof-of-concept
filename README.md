# MCQ Eval — 3-Agent POC (web app)

A deployable Streamlit app. Testers bring their own API key (Groq or
Anthropic), pick a topic, and watch three AI agents cooperate to generate
and evaluate a multiple-choice question.

## What it does

1. **Writer** generates a multiple-choice question on a topic
2. **Solver** tries to answer it (blind, 3x, at non-zero temperature)
3. **Reviewer** critiques clarity, accuracy, single-correctness, difficulty
4. A composite score + decision fires: `pass` / `revise` / `reject_ambiguous`
   / `reject_low_quality` / `flag_answer_key_disputed`

## Local run

```bash
# 1. Unzip this folder and cd into it
cd eval-app

# 2. Install
pip3 install -r requirements.txt

# 3. Run
streamlit run app.py
```

A browser tab opens at `http://localhost:8501`. In the sidebar, pick a
provider and paste your key.

- **Groq key** (free, no card): https://console.groq.com/keys
- **Anthropic key** (paid): https://console.anthropic.com

## Deploy to Streamlit Community Cloud (free)

This is the simplest path. Takes ~5 minutes.

### Step 1 — Put the code on GitHub

1. Create a new **public** repo on GitHub (Streamlit Cloud's free tier
   requires public repos, or use a paid account for private).
2. Clone it locally:
   ```bash
   git clone https://github.com/<you>/<repo>.git
   cd <repo>
   ```
3. Copy the contents of this `eval-app` folder into it. The root of the
   repo should directly contain `app.py`, `requirements.txt`, etc.
4. Commit and push:
   ```bash
   git add .
   git commit -m "Initial POC"
   git push
   ```

**Important:** the `.gitignore` file excludes `.env` and `secrets.toml`
so you don't accidentally commit any local test keys.

### Step 2 — Deploy on Streamlit Cloud

1. Go to https://share.streamlit.io and sign in with GitHub.
2. Click **New app**.
3. Pick your repo and branch (`main`).
4. Main file path: `app.py`
5. Click **Deploy**.

That's it. In ~2 minutes the app is live at a URL like
`https://<your-app>.streamlit.app`. Share that URL with testers.

### Step 3 — Share with testers

Your testers only need:
- The URL
- Their own Groq key (free in 30 seconds) or Anthropic key

Tell them: *"Paste your key in the sidebar. It's only stored in your
browser session — nothing is logged server-side."*

## Security model — what to tell testers

Since testers bring their own keys, this is what they should know:

- **Keys stay in the browser.** Streamlit's `session_state` lives in the
  user's browser tab. When they close it or reload, the key is gone.
- **Keys are sent over HTTPS** to Groq or Anthropic, whichever they picked.
  The app itself doesn't log, store, or forward the key anywhere else.
- **No database.** Run history is in-memory only and resets on reload.
- **Per-session rate limit.** Capped at 20 runs per browser session to
  prevent accidentally draining their quota.

If your testers are privacy-conscious, point them at the source code so
they can see for themselves: all the key handling is in `app.py`, and
the outbound call is in `providers.py`.

## Alternative hosts

If Streamlit Cloud doesn't fit:

- **Hugging Face Spaces** — similar ease, also free. Create a Space with
  the "Streamlit" SDK and push the same files.
- **Render / Railway / Fly.io** — free tiers, more control, need a
  `Procfile` or similar. Overkill for a POC.
- **Run locally and share via ngrok** — fine for a 1-day demo, not for
  ongoing access.

## File structure

```
eval-app/
├── app.py                  # Streamlit UI — all web code
├── providers.py            # GroqProvider + AnthropicProvider + factory
├── agents.py               # WriterAgent, SolverAgent, ReviewerAgent
├── pipeline.py             # run_pipeline() + score_question()
├── requirements.txt        # deps: streamlit, groq, anthropic
├── .python-version         # pins Python 3.11
├── .gitignore              # excludes secrets, pycache
├── .streamlit/
│   └── config.toml         # theme
└── README.md               # this file
```

## Scoring recap

Composite score (0 to 1):

```
score = 0.40 * (solver_agrees_with_writer ? 1 : 0)
      + 0.20 * solver_consistency
      + 0.30 * (reviewer_avg / 5)
      + 0.10 * (no ambiguity flags ? 1 : 0)
```

Decision rules (first match wins):

| Condition                                             | Decision                      |
|-------------------------------------------------------|-------------------------------|
| Majority of solver runs flag ambiguous                | `reject_ambiguous`            |
| Reviewer average < 3.0                                | `reject_low_quality`          |
| Solver disagrees with writer BUT reviewer says "pass" | `flag_answer_key_disputed` 🚩 |
| Solver agrees, reviewer passes, no ambiguity          | `pass` ✅                     |
| Anything else                                         | `revise` ⚠️                   |

The `flag_answer_key_disputed` case is the interesting one — that's when
the Solver and Reviewer together suggest the Writer's answer key is wrong.
These go to human review.

## Customizing models

Edit `providers.py` to change which models each role uses. The role names
(`writer`, `solver`, `reviewer`) are the keys in the `MODELS` dict of
each provider class. For Anthropic, the defaults use Sonnet + Haiku to
keep costs down on a POC — swap in Opus if you want maximum quality.

## Known limitations

- No persistent storage — history resets on reload
- No authentication — whoever has the URL can use it with their own key
- No global rate limiting — only per-session limits
- Streamlit Cloud free tier puts apps to sleep after inactivity; first
  load after sleep can take ~30 seconds

For a production version you'd want: a backend database, user auth, Redis
for rate limiting across sessions, proper observability (e.g. Langfuse),
and probably a human-review dashboard for the `flag_*` decisions.
