"""
Streamlit web app for the 3-agent MCQ eval pipeline.

Design choices you should understand:

1. API KEY HANDLING
   - User picks provider (Groq or Anthropic) and pastes their own key.
   - Key is stored in st.session_state for the browser session only.
   - Never written to disk, never logged, never leaves the user's browser
     except to hit the chosen provider's API.
   - type="password" hides the key as they type.

2. INPUT VALIDATION
   - Topic: 3-200 chars. Too short = probably junk; too long = probably
     someone pasting a prompt-injection attempt.
   - Difficulty: constrained dropdown, not free text.

3. SESSION RATE LIMIT
   - Max 20 pipeline runs per browser session. Prevents someone from
     accidentally (or intentionally) draining their own quota while
     clicking around. Users can reload the page to reset.

4. STATE
   - Run history lives in st.session_state.history (in-memory list).
   - Resets on reload. No database — this is a POC, not production.

5. ERROR UX
   - All exceptions caught and shown as friendly error messages,
   - no raw tracebacks shown to end users.
"""

import time
import streamlit as st

from providers import make_provider
from agents import WriterAgent, SolverAgent, ReviewerAgent
from pipeline import run_pipeline


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MAX_RUNS_PER_SESSION = 20
MIN_TOPIC_LEN = 3
MAX_TOPIC_LEN = 200

DECISION_STYLES = {
    "pass":                     ("✅", "Question passed all checks."),
    "revise":                   ("⚠️", "Question has issues worth revising."),
    "reject_ambiguous":         ("❌", "Solver found the question ambiguous."),
    "reject_low_quality":       ("❌", "Reviewer rated the question poorly."),
    "flag_answer_key_disputed": ("🚩", "Solver disagrees with the writer's "
                                       "answer key — a human should check this."),
}


# ---------------------------------------------------------------------------
# Page config & session state
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="MCQ Eval — 3-Agent POC",
    page_icon="🧠",
    layout="wide",
)

if "history" not in st.session_state:
    st.session_state.history = []
if "run_count" not in st.session_state:
    st.session_state.run_count = 0


# ---------------------------------------------------------------------------
# Sidebar — provider + key + settings
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Setup")

    provider_name = st.radio(
        "Provider",
        ["Groq", "Anthropic"],
        help=(
            "**Groq** — free tier, no credit card (console.groq.com/keys). "
            "Uses Llama + Qwen + gpt-oss.\n\n"
            "**Anthropic** — paid API key. Uses Claude Sonnet + Haiku."
        ),
    )

    api_key = st.text_input(
        f"{provider_name} API key",
        type="password",
        help="Stored in your browser session only. Never saved or logged.",
        placeholder="gsk_..." if provider_name == "Groq" else "sk-ant-...",
    )

    with st.expander("How do I get a key?"):
        if provider_name == "Groq":
            st.markdown(
                "1. Go to [console.groq.com/keys](https://console.groq.com/keys)\n"
                "2. Sign in with Google or email (no card needed)\n"
                "3. Click **Create API Key**, copy it, paste above\n\n"
                "Free tier: ~30 requests/minute, ~1000/day."
            )
        else:
            st.markdown(
                "1. Go to [console.anthropic.com](https://console.anthropic.com)\n"
                "2. Create an account and add credit ($5 minimum)\n"
                "3. Go to **API Keys**, create one, paste above\n\n"
                "No free tier — each run costs a few cents."
            )

    st.divider()

    st.subheader("Generation settings")
    difficulty = st.selectbox("Difficulty", ["easy", "medium", "hard"], index=1)
    solver_runs = st.slider(
        "Solver runs (consistency check)",
        min_value=1, max_value=5, value=3,
        help="How many times the Solver answers the question. More runs "
             "catch more ambiguity but use more API credits.",
    )

    st.divider()
    st.caption(f"Runs this session: {st.session_state.run_count} / "
               f"{MAX_RUNS_PER_SESSION}")
    if st.button("Clear history"):
        st.session_state.history = []
        st.rerun()


# ---------------------------------------------------------------------------
# Main area
# ---------------------------------------------------------------------------
st.title("🧠 MCQ Quality Eval — 3-Agent POC")
st.markdown(
    "A **Writer** generates a multiple-choice question. A **Solver** tries "
    "to answer it blind (multiple times). A **Reviewer** critiques it. "
    "The three signals combine into a quality score and decision.\n\n"
    "Enter a topic below and see how the three agents score the generated question."
)

# Input form
col_topic, col_btn = st.columns([4, 1])
with col_topic:
    topic = st.text_input(
        "Topic",
        placeholder="e.g. photosynthesis, HTTP status codes, the French Revolution",
        max_chars=MAX_TOPIC_LEN,
    )
with col_btn:
    st.write("")  # spacer for alignment
    st.write("")
    run_clicked = st.button("Generate & Evaluate", type="primary",
                            use_container_width=True)


# ---------------------------------------------------------------------------
# Run handler
# ---------------------------------------------------------------------------
def _validate_inputs():
    """Return an error message string, or None if everything's OK."""
    if not api_key or not api_key.strip():
        return "Please enter your API key in the sidebar."
    if not topic or len(topic.strip()) < MIN_TOPIC_LEN:
        return f"Topic must be at least {MIN_TOPIC_LEN} characters."
    if len(topic) > MAX_TOPIC_LEN:
        return f"Topic must be at most {MAX_TOPIC_LEN} characters."
    if st.session_state.run_count >= MAX_RUNS_PER_SESSION:
        return (f"Session limit reached ({MAX_RUNS_PER_SESSION} runs). "
                "Reload the page to reset.")
    return None


if run_clicked:
    err = _validate_inputs()
    if err:
        st.error(err)
    else:
        progress_bar = st.progress(0.0, text="Starting...")
        try:
            provider = make_provider(provider_name, api_key.strip())
            writer = WriterAgent(provider)
            solver = SolverAgent(provider)
            reviewer = ReviewerAgent(provider)

            def _on_progress(msg, frac):
                progress_bar.progress(frac, text=msg)

            result = run_pipeline(
                writer, solver, reviewer,
                topic=topic.strip(),
                difficulty=difficulty,
                solver_runs=solver_runs,
                progress_callback=_on_progress,
            )
            progress_bar.progress(1.0, text="Done!")
            time.sleep(0.3)
            progress_bar.empty()

            st.session_state.history.insert(0, result)
            st.session_state.run_count += 1

        except Exception as e:
            progress_bar.empty()
            # Show a friendly error. Full exception text is still useful for
            # debugging so we include it, but it's not a raw traceback.
            st.error(f"Something went wrong: {e}")
            st.info(
                "Common causes:\n"
                "- Invalid API key (check for typos or extra spaces)\n"
                "- Rate limit hit (wait 30–60 seconds and try again)\n"
                "- Model returned malformed JSON (try again — non-deterministic)"
            )


# ---------------------------------------------------------------------------
# Results display
# ---------------------------------------------------------------------------
def _render_result(result: dict, idx: int):
    q = result["question"]
    sc = result["score"]
    icon, blurb = DECISION_STYLES.get(sc["decision"], ("❓", sc["decision"]))

    with st.container(border=True):
        top_l, top_r = st.columns([3, 2])
        with top_l:
            st.markdown(f"### {icon} {q['question']}")
            st.caption(f"Topic: *{result['topic']}*")
        with top_r:
            st.metric("Composite score", f"{sc['score']:.2f} / 1.00")
            st.caption(f"**{sc['decision'].replace('_', ' ').title()}** — {blurb}")

        # Options table
        for k, v in q["options"].items():
            mark = "  ✅" if k == q["correct_answer"] else ""
            st.markdown(f"- **{k}.** {v}{mark}")

        # Details
        with st.expander("Details — agents' raw outputs"):
            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown("**Writer's explanation**")
                st.write(q.get("explanation", "—"))
            with c2:
                st.markdown("**Solver picks (blind)**")
                picks = [r["chosen_answer"] for r in result["solver_runs"]]
                st.write(f"Runs: {picks}")
                st.write(f"Majority: **{sc['solver_majority']}** "
                         f"(consistency {sc['solver_consistency']:.0%})")
                st.write(f"Agrees with writer: "
                         f"{'✅' if sc['solver_agrees_with_writer'] else '❌'}")
                st.write(f"Ambiguity flags: {sc['ambiguous_flags']}")
            with c3:
                st.markdown("**Reviewer ratings (1-5)**")
                rv = result["reviewer"]
                st.write(f"Clarity: {rv['clarity']}")
                st.write(f"Accuracy: {rv['accuracy']}")
                st.write(f"Single correct: {rv['single_correct']}")
                st.write(f"Difficulty: {rv['difficulty_appropriate']}")
                st.write(f"Verdict: **{rv['verdict']}**")
                if rv.get("issues"):
                    st.write("Issues:")
                    for issue in rv["issues"]:
                        st.caption(f"• {issue}")


if st.session_state.history:
    st.divider()
    st.subheader(f"📋 History (this session) — {len(st.session_state.history)} runs")
    for i, result in enumerate(st.session_state.history):
        _render_result(result, i)
else:
    st.divider()
    st.info("Your generated questions will appear here. Enter a topic above "
            "and click **Generate & Evaluate** to get started.")


# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.divider()
st.caption(
    "This is a POC. Your API key is stored only in your browser session and "
    "never saved on the server. Reload the page to clear all state."
)
