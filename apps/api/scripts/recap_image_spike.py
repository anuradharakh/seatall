"""R1 spike: can a Vertex AI image model draw a funny recap card for a finished outing, and what does it cost and how long does it take?

A throw-away script, not part of the app. It makes real image calls (cents each) with your own Google login, changes nothing on GCP,
and writes the pictures to a folder OUTSIDE the repo.

    cd apps/api
    SEATALL_ENV_FILE=/path/to/apps/api/.env python scripts/recap_image_spike.py --dry-run
    SEATALL_ENV_FILE=... python scripts/recap_image_spike.py --model gemini-2.5-flash-image --style sticker --out /tmp/recap

Needs `gcloud auth application-default login` and GCP_PROJECT_ID (from the env file). The scene comes from a made-up plan: no real people,
no private preferences. Rule for the prompt: no text inside the picture (models misspell it); the caption is added by the app.
"""
import argparse
import os
import sys
import time
from pathlib import Path

PLAN = {  # made up; the real feature reads these from the plan record
    "occasion": "Friday dinner with friends",
    "place": "a cosy Italian restaurant, then live jazz",
    "party": 6,
    "mood": "warm, candlelit, a little silly",
}

STYLES = {
    "sticker": "a flat vector sticker illustration, bold outlines, warm terracotta and cream colours, playful",
    "paper-cut": "a layered paper-cut collage illustration, soft shadows, warm terracotta, cream and deep brown",
    "poster": "a retro travel-poster illustration, simple shapes, warm terracotta and cream palette",
}


def prompt_for(plan: dict, style: str) -> str:
    return (f"Draw {STYLES[style]}. Scene: {plan['party']} cartoon friends celebrating a {plan['occasion']} at {plan['place']}; "
            f"mood: {plan['mood']}. Show a long table with pasta and wine glasses, a small jazz band in the background, someone laughing "
            f"with a forkful of spaghetti. Cartoon characters only: not realistic people, no real faces. "
            f"IMPORTANT: do not draw any text, letters, numbers or logos anywhere in the picture. Wide 16:9 composition.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="gemini-2.5-flash-image")
    ap.add_argument("--location", default="us-central1", help="the 3.x image models are served on 'global'")
    ap.add_argument("--style", default="sticker", choices=list(STYLES))
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true", help="print the prompt and the plan, call nothing")
    args = ap.parse_args()
    print("model   :", args.model, "| location:", args.location, "| style:", args.style)
    print("prompt  :", prompt_for(PLAN, args.style))
    if args.dry_run:
        return 0
    env = os.getenv("SEATALL_ENV_FILE")
    if env:
        from dotenv import load_dotenv
        load_dotenv(env)
    project = os.getenv("GCP_PROJECT_ID")
    if not project:
        print("GCP_PROJECT_ID is not set (use SEATALL_ENV_FILE)")
        return 2
    out = Path(args.out or "recap_spike_out")
    out.mkdir(parents=True, exist_ok=True)
    from google import genai
    from google.genai import types
    client = genai.Client(vertexai=True, project=project, location=args.location)
    t0 = time.time()
    r = client.models.generate_content(
        model=args.model, contents=prompt_for(PLAN, args.style),
        config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]))
    secs = time.time() - t0
    saved = 0
    for cand in r.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if getattr(part, "inline_data", None) and part.inline_data.data:
                path = out / f"{args.model}_{args.style}_{int(t0)}.png"
                path.write_bytes(part.inline_data.data)
                print("saved   :", path, f"({len(part.inline_data.data) // 1024} KB, {part.inline_data.mime_type})")
                saved += 1
            elif getattr(part, "text", None):
                print("text    :", part.text[:200])
    u = r.usage_metadata
    print(f"seconds : {secs:.1f}")
    print("usage   :", {k: getattr(u, k, None) for k in ("prompt_token_count", "candidates_token_count", "total_token_count")} if u else None)
    return 0 if saved else 1


if __name__ == "__main__":
    sys.exit(main())
