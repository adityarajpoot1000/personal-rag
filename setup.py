"""
setup.py — one-command installer for Personal RAG server

Usage:
    python setup.py
"""

import os
import sys
import subprocess
import platform
import shutil
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
VENV = ROOT / "rag_env"
PIP  = VENV / ("Scripts/pip" if platform.system() == "Windows" else "bin/pip")
PY   = VENV / ("Scripts/python" if platform.system() == "Windows" else "bin/python")

REQUIRED_PYTHON = (3, 10)

BANNER = """
╔═══════════════════════════════════════════╗
║         Personal RAG  —  Setup           ║
╚═══════════════════════════════════════════╝
"""


def fail(msg: str):
    print(f"\n  ✗  {msg}")
    sys.exit(1)


def ok(msg: str):
    print(f"  ✓  {msg}")


def step(msg: str):
    print(f"\n──  {msg}")


def run(cmd, **kwargs):
    result = subprocess.run(cmd, **kwargs)
    if result.returncode != 0:
        fail(f"Command failed: {' '.join(str(c) for c in cmd)}")
    return result


def check_python():
    step("Checking Python version")
    v = sys.version_info
    if (v.major, v.minor) < REQUIRED_PYTHON:
        fail(f"Python {REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]}+ required, found {v.major}.{v.minor}")
    ok(f"Python {v.major}.{v.minor}.{v.micro}")


def create_venv():
    step("Creating virtual environment")
    if VENV.exists():
        ok("rag_env/ already exists — skipping")
        return
    run([sys.executable, "-m", "venv", str(VENV)])
    ok("Created rag_env/")


def install_deps():
    step("Installing Python dependencies (this may take a few minutes)")
    run([str(PIP), "install", "--upgrade", "pip", "-q"])
    run([str(PIP), "install", "-r", str(ROOT / "requirements.txt"), "-q"])
    ok("All dependencies installed")


def check_external(name: str, install_hint: str) -> bool:
    if shutil.which(name):
        ok(f"{name} found")
        return True
    print(f"  ⚠  {name} not found — {install_hint}")
    return False


def check_externals():
    step("Checking external services")
    system = platform.system()

    if system == "Darwin":
        mongo_hint  = "brew install mongodb-community"
        qdrant_hint = "brew install qdrant  OR  download from github.com/qdrant/qdrant/releases"
        ollama_hint = "brew install ollama"
    elif system == "Linux":
        mongo_hint  = "https://www.mongodb.com/docs/manual/installation/"
        qdrant_hint = "https://qdrant.tech/documentation/quick-start/"
        ollama_hint = "curl -fsSL https://ollama.com/install.sh | sh"
    else:
        mongo_hint  = "https://www.mongodb.com/try/download/community"
        qdrant_hint = "https://qdrant.tech/documentation/quick-start/"
        ollama_hint = "https://ollama.com/download"

    check_external("mongod",  mongo_hint)
    check_external("qdrant",  qdrant_hint)
    check_external("ollama",  ollama_hint)


def pull_ollama_models():
    step("Pulling Ollama models (bge-m3 for embedding, gemma3:1b for query expansion)")
    if not shutil.which("ollama"):
        print("  ⚠  Ollama not found — skipping model pull. Pull manually:")
        print("       ollama pull bge-m3")
        print("       ollama pull gemma3:1b")
        return

    for model in ["bge-m3", "gemma3:1b"]:
        print(f"     Pulling {model}…")
        result = subprocess.run(["ollama", "pull", model], capture_output=True)
        if result.returncode == 0:
            ok(f"{model} ready")
        else:
            print(f"  ⚠  Could not pull {model} — try: ollama pull {model}")


def create_api_keys():
    step("Setting up API keys file")
    keys_file = ROOT / ".api_keys"
    example   = ROOT / ".api_keys.example"

    if keys_file.exists():
        ok(".api_keys already exists — skipping")
        return

    if example.exists():
        shutil.copy(example, keys_file)
        ok("Created .api_keys from .api_keys.example")
    else:
        keys_file.write_text(
            "GROQ_API_KEY=\nOPENAI_API_KEY=\nANTHROPIC_API_KEY=\nGEMINI_API_KEY=\n"
        )
        ok("Created empty .api_keys")

    print()
    print("     ┌─────────────────────────────────────────────────────┐")
    print("     │  Add your Groq API key to .api_keys for fast        │")
    print("     │  cloud generation (free at console.groq.com)        │")
    print("     │                                                     │")
    print("     │  GROQ_API_KEY=gsk_...                               │")
    print("     └─────────────────────────────────────────────────────┘")


def make_run_executable():
    step("Making run.sh executable")
    run_sh = ROOT / "run.sh"
    if run_sh.exists() and platform.system() != "Windows":
        run_sh.chmod(0o755)
        ok("run.sh is executable")


def print_summary():
    print()
    print("╔═══════════════════════════════════════════════════════════╗")
    print("║                    Setup complete  ✓                     ║")
    print("╠═══════════════════════════════════════════════════════════╣")
    print("║                                                           ║")
    print("║  1.  Start all services:                                  ║")
    print("║        bash run.sh                                        ║")
    print("║                                                           ║")
    print("║  2.  Load the Chrome extension:                           ║")
    print("║        chrome://extensions  →  Load unpacked  →          ║")
    print("║        select the  extension/  folder                     ║")
    print("║                                                           ║")
    print("║  3.  Browse claude.ai or perplexity.ai — conversations    ║")
    print("║      are captured automatically.                          ║")
    print("║                                                           ║")
    print("║  4.  Click the extension icon to open the sidebar         ║")
    print("║      and search your history.                             ║")
    print("║                                                           ║")
    print("║  Optional: add your Groq key to .api_keys for            ║")
    print("║  faster cloud generation instead of local Ollama.        ║")
    print("╚═══════════════════════════════════════════════════════════╝")
    print()


def main():
    print(BANNER)
    check_python()
    create_venv()
    install_deps()
    check_externals()
    pull_ollama_models()
    create_api_keys()
    make_run_executable()
    print_summary()


if __name__ == "__main__":
    main()
