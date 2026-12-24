import os

import requests


def main() -> int:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Missing GROQ_API_KEY env var")

    r = requests.get(
        "https://api.groq.com/openai/v1/models",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=20,
    )
    r.raise_for_status()
    payload = r.json()
    for m in payload.get("data", []):
        print(m.get("id"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
