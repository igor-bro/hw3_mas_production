"""Автоматичний прогін evals, MAS demo та HITL.

Запуск:
    python run_full_demo.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def run(cmd: list[str], timeout: int = 600) -> int:
    print("\n>>>", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=ROOT, timeout=timeout)
    print("exit:", proc.returncode)
    return proc.returncode


def main() -> None:
    codes = []
    codes.append(run([PY, "evals.py"], timeout=120))
    codes.append(run([PY, "red_team.py"], timeout=60))
    codes.append(run([PY, "-m", "pytest", "tests/test_mcp_async.py", "-q"], timeout=120))
    codes.append(run([PY, "guardrails.py"], timeout=30))
    codes.append(run([PY, "langchain_mcp_agent.py"], timeout=120))
    codes.append(run([PY, "observability.py"], timeout=60))
    codes.append(run([PY, "mas_langgraph.py", "--demo3", "--thread", "full-demo"], timeout=900))

    # persistence + HITL
    codes.append(run([PY, "persistence_demo.py", "start", "--thread", "persist-full"], timeout=180))
    codes.append(run([PY, "persistence_demo.py", "state", "--thread", "persist-full"], timeout=60))
    codes.append(
        run([PY, "persistence_demo.py", "resume-approve", "--thread", "persist-full"], timeout=120)
    )
    codes.append(
        run([PY, "hitl.py", "unlock", "--decision", "reject", "--thread", "hitl-rej"], timeout=180)
    )

    summary = {
        "all_ok": all(c == 0 for c in codes),
        "exit_codes": codes,
        "trajectory_exists": (ROOT / "trajectory.json").exists(),
        "eval_exists": (ROOT / "eval_results.json").exists(),
        "red_team_exists": (ROOT / "red_team_results.json").exists(),
    }
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    (ROOT / "full_demo_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    raise SystemExit(0 if summary["all_ok"] else 1)


if __name__ == "__main__":
    main()
