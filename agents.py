"""
Three agents. Each wraps a prompt + a provider call.

The provider is passed in from the UI and handles Groq/Anthropic under the
hood — agents don't know which one they're using.
"""

import time


class WriterAgent:
    def __init__(self, provider):
        self.provider = provider

    def generate(self, topic: str, difficulty: str = "medium") -> dict:
        prompt = f"""You are an expert assessment question writer.

Write ONE multiple-choice question on: "{topic}"
Difficulty: {difficulty}

Rules:
- Exactly 4 options labelled A, B, C, D
- Exactly ONE option is correct; the other three are plausible but wrong
- Tests understanding, not memorised trivia
- Self-contained (no "see diagram", no outside context)

Respond with ONLY valid JSON:
{{
  "question": "...",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
  "correct_answer": "A",
  "explanation": "why that answer is correct"
}}
"""
        return self.provider.chat("writer", prompt, temperature=0.7)


class SolverAgent:
    def __init__(self, provider):
        self.provider = provider

    def solve(self, question: str, options: dict, temperature: float = 0.7) -> dict:
        options_str = "\n".join(f"{k}. {v}" for k, v in options.items())
        prompt = f"""Answer this multiple-choice question.

Question: {question}

Options:
{options_str}

Pick the single best option. If the question is ambiguous, has two equally
correct answers, or cannot be answered as stated, set is_ambiguous = true.

Respond with ONLY valid JSON:
{{
  "chosen_answer": "A",
  "reasoning": "...",
  "is_ambiguous": false
}}
"""
        return self.provider.chat("solver", prompt, temperature=temperature)

    def solve_multiple(self, question: str, options: dict, n: int = 3) -> list:
        results = []
        for _ in range(n):
            results.append(self.solve(question, options, temperature=0.8))
            time.sleep(0.3)  # gentle pacing under rate limits
        return results


class ReviewerAgent:
    def __init__(self, provider):
        self.provider = provider

    def review(self, question: str, options: dict, claimed_answer: str) -> dict:
        options_str = "\n".join(f"{k}. {v}" for k, v in options.items())
        prompt = f"""You are reviewing an assessment question for quality.

Question: {question}

Options:
{options_str}

Writer's claimed correct answer: {claimed_answer}

Rate each dimension 1-5 (5 = best):
- clarity: is the question unambiguously worded?
- accuracy: is the claimed answer actually correct?
- single_correct: is EXACTLY one option correct?
- difficulty_appropriate: does it test real understanding?

List specific issues. Give a verdict: "pass", "revise", or "reject".

Respond with ONLY valid JSON:
{{
  "clarity": 5,
  "accuracy": 5,
  "single_correct": 5,
  "difficulty_appropriate": 5,
  "issues": ["..."],
  "verdict": "pass"
}}
"""
        return self.provider.chat("reviewer", prompt, temperature=0.3)
