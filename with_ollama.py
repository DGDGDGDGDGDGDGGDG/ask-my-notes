"""Run a command while signed in to the shared Ollama server (see ollama_service.py).

Usage: python with_ollama.py <command> [arguments...]

Ollama is started if it is off, kept running while the command runs, and afterwards stopped
only if a program following the convention started it and no other program still uses it.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ollama_service import ollama  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    with ollama():
        code = subprocess.run(sys.argv[1:]).returncode
    sys.exit(code)
