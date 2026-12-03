"""R5 spike: can Veo turn a recap card picture into a short clip, how long does it take and what does it need?

A throw-away script, not part of the app. It makes ONE real video call per run (billed by the second of video: check the Vertex AI
pricing page and your billing report) with your own Google login, changes nothing on GCP, and writes the clip OUTSIDE the repo.

    cd apps/api
    SEATALL_ENV_FILE=/path/to/apps/api/.env python scripts/recap_video_spike.py --image card.jpg --dry-run
    SEATALL_ENV_FILE=... python scripts/recap_video_spike.py --image card.jpg --model veo-3.1-lite-generate-001 --seconds 4 --out /tmp/recap

The default is the cheapest setup: the lite model, 4 seconds, no sound. The card picture is the first frame, so the style stays the
same as the recap card. The prompt asks for gentle movement only (no new people, no text).
"""
import argparse
import mimetypes
import os
import sys
import time
from pathlib import Path

PROMPT = ("Gently animate this cartoon illustration: the friends laugh and raise their glasses, a soft candlelight flicker, a slow "
          "camera push-in. Keep the same cartoon style and the same characters. Do not add new people, text, letters or logos.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True, help="the recap card picture to animate")
    ap.add_argument("--model", default="veo-3.1-lite-generate-001")
    ap.add_argument("--location", default="us-central1")
    ap.add_argument("--seconds", type=int, default=4)
    ap.add_argument("--audio", action="store_true", help="also generate sound (off by default)")
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true", help="print what would be sent, call nothing")
    args = ap.parse_args()
    print("model :", args.model, "| location:", args.location, "| seconds:", args.seconds, "| audio:", args.audio)
    print("image :", args.image)
    print("prompt:", PROMPT)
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
    from google import genai
    from google.genai import types
    client = genai.Client(vertexai=True, project=project, location=args.location)
    data = Path(args.image).read_bytes()
    mime = mimetypes.guess_type(args.image)[0] or "image/png"
    t0 = time.time()
    op = client.models.generate_videos(
        model=args.model, prompt=PROMPT, image=types.Image(image_bytes=data, mime_type=mime),
        config=types.GenerateVideosConfig(aspect_ratio="16:9", duration_seconds=args.seconds, number_of_videos=1, generate_audio=args.audio))
    print("started, waiting for the clip...")
    while not op.done:
        time.sleep(10)
        op = client.operations.get(op)
        print(f"  {time.time() - t0:.0f}s")
    secs = time.time() - t0
    if getattr(op, "error", None):
        print("error :", op.error)
        return 1
    videos = (op.response.generated_videos if op.response else None) or []
    if not videos:
        print("no clip returned (the model may have refused):", getattr(op.response, "rai_media_filtered_reasons", None))
        return 1
    out = Path(args.out or "recap_spike_out")
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.model}_{args.seconds}s_{int(t0)}.mp4"
    video = videos[0].video
    if getattr(video, "video_bytes", None):
        path.write_bytes(video.video_bytes)
    else:
        print("the clip was returned as a link, not bytes:", getattr(video, "uri", None))
        return 1
    print(f"saved : {path} ({path.stat().st_size // 1024} KB)")
    print(f"seconds to make a {args.seconds}s clip: {secs:.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
