"""Semantic extraction by prompting a local Ollama model."""

from __future__ import annotations

import re
from typing import Any, Callable, Sequence

import requests

from scripts.semantics.semantic_pipeline import FOCUS_MARKER, SemanticScore, TargetContext


DEFAULT_HOST = "http://localhost:11434"
FOCUS_NOTE = (
    f"In the transcript, {FOCUS_MARKER}[...] marks the focus phrase. Answer only "
    "about that marked occurrence; other occurrences of the same words are context."
)
DEFAULT_QUESTION = (
    "determine if, in the provided transcript, the phrase some people is used to "
    "mean some but not all people. answer with 1 for some but not all, 0 and the "
    "values in between for intermediaries."
)
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)
_NUMBER = re.compile(r"(?<![\w.])(?:0?\.\d+|[01](?:\.\d+)?)(?![\w.])")


def build_prompt(target: TargetContext, question: str = DEFAULT_QUESTION) -> str:
    return f"transcript [ {target.marked_transcript} ]\n{FOCUS_NOTE}\n{question}"


def parse_score(response: str) -> float | None:
    """Return the first number in [0, 1] in the model's answer, if any."""
    match = _NUMBER.search(_THINK_BLOCK.sub("", response))
    return float(match.group()) if match else None


class OllamaExtractor:
    """Ask an Ollama model to score each target context, one request per target."""

    def __init__(
        self,
        model: str,
        *,
        question: str = DEFAULT_QUESTION,
        host: str = DEFAULT_HOST,
        options: dict[str, Any] | None = None,
        timeout: float = 300,
        prompt_builder: Callable[[TargetContext], str] | None = None,
        name: str | None = None,
    ) -> None:
        self.model = model
        self.question = question
        # Replaces build_prompt(target, question) entirely, including FOCUS_NOTE.
        self.prompt_builder = prompt_builder
        self.host = host.rstrip("/")
        # Deterministic by default so reruns give the same score.
        self.options = {"temperature": 0, **(options or {})}
        self.timeout = timeout
        self.name = name or f"ollama:{model}"

    def generate(self, prompt: str) -> str:
        response = requests.post(
            f"{self.host}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": self.options,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return str(response.json().get("response", ""))

    def __call__(self, targets: Sequence[TargetContext]) -> list[SemanticScore]:
        scores: list[SemanticScore] = []
        for target in targets:
            prompt = (
                self.prompt_builder(target)
                if self.prompt_builder
                else build_prompt(target, self.question)
            )
            answer = self.generate(prompt)
            scores.append(SemanticScore(parse_score(answer), {"prompt": prompt, "response": answer}))
        return scores
