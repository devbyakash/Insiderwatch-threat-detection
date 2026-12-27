"""Tests how well questions are understood, with the real model and with keywords only.

    python -m simulator.ask_score [--final] [--keywords]
"""

import argparse
import sys
import time
from datetime import date
from pathlib import Path

from server.config import LLM, OLLAMA
from server.ollama import connect
from server.questions import SCHEMA, Unclear, by_keywords, by_model, understand

TESTS = Path(__file__).resolve().parent.parent / "tests"
TODAY = date(2026, 12, 27)
USERS = [f"EMP{n:03}" for n in range(1, 21)]
DEPARTMENTS = {"Development", "HR", "Finance", "Sales", "IT"}


def read(name: str) -> list[tuple[str, str]]:
    lines = (TESTS / name).read_text(encoding="utf-8").splitlines()
    return [tuple(part.strip() for part in line.split("|", 1)) for line in lines if line and not line.startswith("#")]


def understood(question: str, choose) -> str:
    """Like "risk" or "activity:usb". "no" means the question was turned down."""
    try:
        q = understand(question, TODAY, USERS, DEPARTMENTS, choose)
    except Unclear:
        return "no"
    return f"{q.topic}:{q.subject}" if q.topic == "activity" and not q.user else q.topic


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m simulator.ask_score")
    parser.add_argument("--final", action="store_true", help="the questions that were never used for adjusting")
    parser.add_argument("--keywords", action="store_true", help="without the model")
    args = parser.parse_args()
    ask = None if args.keywords else connect(OLLAMA, LLM)
    choose = (lambda t: (*by_model(t, lambda p: ask(p, 0, SCHEMA)), "model")) if ask else (lambda t: (*by_keywords(t), "keywords"))
    questions, results, times = read("questions_final.txt" if args.final else "questions_practice.txt"), [], []
    for wanted, question in questions:
        started = time.perf_counter()
        got = understood(question, choose)
        times.append(time.perf_counter() - started)
        results.append((wanted, got))
        if got != wanted:
            print(f"wanted {wanted:<20} got {got:<20} {question}", flush=True)
    good = [r for r in results if r[0] != "no"]
    bad = [r for r in results if r[0] == "no"]
    print(f"{'Local AI' if ask else 'Keywords'}: understood {sum(w == g for w, g in good)} of {len(good)}, "
          f"wrong answer {sum(g not in (w, 'no') for w, g in good)}, turned down {sum(g == 'no' for _, g in good)}. "
          f"Can't be answered: turned down {sum(g == 'no' for _, g in bad)} of {len(bad)}.")
    times.sort()
    print(f"Time per question: usually {times[len(times) // 2]:.1f} s, longest {times[-1]:.1f} s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
