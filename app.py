"""Entry point for Hugging Face Spaces (Gradio Blank SDK, free CPU Basic tier).

Hugging Face Spaces executes ``python app.py`` and routes HTTPS traffic to
port 7860. This launches Monopoly directly in Cloud Multi-Room mode.
"""
from __future__ import annotations

import os

import server


def main() -> int:
    os.environ.setdefault("MONOPOLY_CLOUD", "1")
    port = os.environ.get("PORT", "7860")
    return server.main(["--cloud", "--port", port, "--no-browser"])


if __name__ == "__main__":
    raise SystemExit(main())
