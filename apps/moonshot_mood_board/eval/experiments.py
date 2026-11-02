"""Compare scoring variants against the human ratings, in one process.

Venue photos are fetched live, embedded in memory and discarded when the process ends: nothing
derived from Places photos is written anywhere, and this script saves no results.

Run from apps/moonshot_mood_board (needs `gcloud auth application-default login`):
    .venv/bin/python -m eval.experiments                 # tuning venues only
    .venv/bin/python -m eval.experiments --subset holdout --only base3,<chosen>   # once, at the end
"""
import argparse
import csv
import json

import numpy as np

from src import config
from src import embeddings as emb
from src import scoring
from src.places import fetch_photos

from .compare import load_ratings, ndcg, precision_at_k, spearman, split_venues

MAX_PHOTOS = 8
FOOD = "A close-up photo of a plate of food or a drink on a table."
ROOM = "A photo of the inside of a restaurant or bar: the room, the seating, the lighting."


def read_venues():
    rows = []
    for name in ("venues.csv", "venues_round2.csv"):
        with open(config.EVAL_DIR / name, newline="") as f:
            rows += list(csv.DictReader(f))
    return rows


def venue_photo_embeddings(venues, n=MAX_PHOTOS):
    """{venue_id: (n, dim) array}, photos fetched live and dropped right after embedding."""
    def one(v):
        photos = fetch_photos(v["place_id"], n=n)
        vecs = [emb.embed_image_bytes(p.data, p.mime_type) for p in photos]
        del photos
        return v["venue_id"], np.array(vecs)
    return dict(one(v) for v in venues)             # sequential: the shared Gemini client is not thread-safe


def board_inputs(w_img):
    boards = [b for n in ("boards.json", "boards_round2.json") for b in json.loads((config.EVAL_DIR / n).read_text())]
    anchors = emb.ontology_anchors()
    out = {}
    for b in boards:
        imgs = [emb.mood_image_embedding(f) for f in b["images"]]
        txt = emb.embed_text(b["text"])
        out[b["board_id"]] = (scoring.board_profile(imgs, txt, anchors, w_img, 1 - w_img),
                              scoring.board_embedding(imgs, txt, w_img, 1 - w_img))
    return anchors, out


def zscore(x):
    x = np.asarray(x, dtype=float)
    return (x - x.mean()) / (x.std() or 1.0)


def venue_vectors(photos, k, drop_food, food_sim):
    """{venue_id: normalized venue vector} from the first k photos, optionally skipping food shots."""
    out = {}
    for vid, P in photos.items():
        idx = list(range(len(P)))
        if drop_food:
            kept = [i for i in idx if food_sim(P[i]) < 0]
            idx = kept or idx
        out[vid] = scoring.mean_embedding(P[idx[:k]])
    return out


def run_variant(name, photos, anchors_boards, food_sim, k=3, drop_food=False, center=False, w_img=0.6, blend=False,
                top_photo=False):
    anchors, boards = anchors_boards[w_img]
    vv = venue_vectors(photos, k, drop_food, food_sim)
    ids = sorted(vv)
    pool = np.mean([vv[v] for v in ids], axis=0)
    prof = {v: scoring.vibe_profile(vv[v], anchors) for v in ids}
    scores = {}                                              # {board: {venue: score}}
    for b, (bprof, bemb) in boards.items():
        pm = [scoring.profile_match(bprof, prof[v]) for v in ids]
        if top_photo:                                         # mean of the 2 best photos, instead of the mean photo
            dc = [np.mean(sorted([scoring.cosine(bemb, p) for p in photos[v][:k]])[-2:]) for v in ids]
        elif center:
            c = lambda x: x - pool
            dc = [scoring.cosine(c(bemb), c(vv[v])) for v in ids]
        else:
            dc = [scoring.cosine(bemb, vv[v]) for v in ids]
        s = zscore(pm) + zscore(dc) if blend else (pm if name.startswith("pm") else dc)
        scores[b] = dict(zip(ids, s))
    return scores


def evaluate(scores, ratings, keep):
    rows = {}
    for b, vr in ratings.items():
        vs = sorted(v for v in vr if (keep is None or v in keep) and v in scores[b])
        t = [np.mean(list(vr[v].values())) for v in vs]
        p = [scores[b][v] for v in vs]
        rows[b] = (spearman(t, p), precision_at_k(t, p), ndcg(t, p))
    return rows


def ceiling_and_random(ratings, keep, trials=500):
    """Each rater against the mean of the other raters (the best a model could hope for), and a shuffle baseline."""
    rng = np.random.default_rng(0)
    ceil, rand = {}, {}
    for b, vr in ratings.items():
        vs = sorted(v for v in vr if keep is None or v in keep)
        raters = sorted({r for v in vs for r in vr[v]})
        c = []
        for r in raters:
            mine = [vr[v][r] for v in vs]
            rest = [np.mean([x for q, x in vr[v].items() if q != r]) for v in vs]
            c.append(spearman(mine, rest))
        t = [np.mean(list(vr[v].values())) for v in vs]
        ceil[b] = float(np.nanmean(c))
        rand[b] = float(np.mean([precision_at_k(t, rng.permutation(len(t))) for _ in range(trials)]))
    return ceil, rand


# What someone might type instead of our sentences (written before looking at any result).
KEYWORDS = {
    "romantic": "candlelit, intimate, warm low light, wine",
    "nightlife": "packed, loud music, high energy, drinks",
    "casual": "easygoing, relaxed, comfy seating, neighborhood spot",
    "upscale": "white tablecloths, elegant, formal, special occasion",
    "outdoor": "patio, rooftop, greenery, open-air",
}


def text_ablation(ratings, k=5):
    """How much the board's text matters for the final method (centered cosine, fixed reference, 5 photos).

    Variants: our full sentence at several image weights, no text (images only), text only, short keywords,
    and the WRONG board's sentence (a negative control: it should hurt). Each venue is centered on the mean
    of the other venues, as in score_venues. Reported on all 40 venues and on tune / holdout separately."""
    venues = read_venues()
    photos = venue_photo_embeddings(venues, n=k)
    vv = venue_vectors(photos, k, False, None)
    ids = sorted(vv)
    ref = {v: scoring.reference_vector([vv[o] for o in ids if o != v]) for v in ids}
    boards = [b for n in ("boards.json", "boards_round2.json") for b in json.loads((config.EVAL_DIR / n).read_text())]
    names = [b["board_id"] for b in boards]
    imgs = {b["board_id"]: [emb.mood_image_embedding(f) for f in b["images"]] for b in boards}
    full = {b["board_id"]: b["text"] for b in boards}
    wrong = {n: full[names[(i + 1) % len(names)]] for i, n in enumerate(names)}
    embed = {}
    def vec(text):
        if text not in embed:
            embed[text] = emb.embed_text(text)
        return embed[text]

    variants = {
        "full text, 60/40 (current)": (full, 0.6),
        "images only (no text)":      (full, 1.0),
        "full text, 80/20":           (full, 0.8),
        "full text, 40/60":           (full, 0.4),
        "full text, 20/80":           (full, 0.2),
        "text only (no images)":      (full, 0.0),
        "keywords, 60/40":            (KEYWORDS, 0.6),
        "keywords, 80/20":            (KEYWORDS, 0.8),
        "keywords only (no images)":  (KEYWORDS, 0.0),
        "WRONG board's text, 60/40":  (wrong, 0.6),
    }
    subsets = {"all": None, "tune": split_venues("tune"), "holdout": split_venues("holdout")}
    print("\ncentered cosine, 5 photos; mean Spearman over the 5 boards vs the human mean")
    print(f"{'variant':30}" + "".join(f"{n[:8]:>9}" for n in names) + f"{'ALL':>7}{'tune':>7}{'holdout':>9}{'p@5':>6}")
    for name, (texts, w_img) in variants.items():
        res = {}
        for sub, keep in subsets.items():
            per = []
            for b in names:
                bemb = scoring.board_embedding(imgs[b], vec(texts[b]), w_img, 1 - w_img)
                sc = {v: scoring.centered_cosine(bemb, vv[v], ref[v]) for v in ids}
                vs = sorted(v for v in ratings[b] if (keep is None or v in keep) and v in sc)
                t = [np.mean(list(ratings[b][v].values())) for v in vs]
                p = [sc[v] for v in vs]
                per.append((spearman(t, p), precision_at_k(t, p)))
            res[sub] = per
        print(f"{name:30}" + "".join(f"{x[0]:9.2f}" for x in res["all"])
              + f"{np.mean([x[0] for x in res['all']]):7.2f}{np.mean([x[0] for x in res['tune']]):7.2f}"
              f"{np.mean([x[0] for x in res['holdout']]):9.2f}{np.mean([x[1] for x in res['all']]):6.2f}")


def small_pools(ratings, k=5, sizes=(5, 8, 12), trials=300):
    """Robustness check of centering when the candidate pool is small, over all venues.

    Per random pool of n venues and per board: Spearman of the pool's ranking with the human mean, for
    uncentered cosine, pool-centered cosine, fixed-reference cosine (reference = mean of venues OUTSIDE the pool,
    so it never sees the pool) and profile_match. Averaged over trials."""
    venues = read_venues()
    photos = venue_photo_embeddings(venues)
    vv = venue_vectors(photos, k, False, None)
    ids = sorted(vv)
    anchors, boards = board_inputs(0.6)
    prof = {v: scoring.vibe_profile(vv[v], anchors) for v in ids}
    rng = np.random.default_rng(7)
    print(f"\nrandom pools, {trials} trials each, k={k} photos; mean Spearman within the pool vs human mean")
    print(f"{'pool size':>9}{'uncentered':>12}{'pool-centered':>15}{'fixed ref':>11}{'profile_match':>15}")
    for n in sizes:
        acc = {m: [] for m in ("raw", "pool", "ref", "pm")}
        for _ in range(trials):
            pool = list(rng.choice(ids, n, replace=False))
            outside = np.mean([vv[v] for v in ids if v not in pool], axis=0)
            pmean = np.mean([vv[v] for v in pool], axis=0)
            for b, (bprof, bemb) in boards.items():
                if b not in ratings or not all(v in ratings[b] for v in pool):
                    continue
                t = [np.mean(list(ratings[b][v].values())) for v in pool]
                sc = {"raw": [scoring.cosine(bemb, vv[v]) for v in pool],
                      "pool": [scoring.cosine(bemb - pmean, vv[v] - pmean) for v in pool],
                      "ref": [scoring.cosine(bemb - outside, vv[v] - outside) for v in pool],
                      "pm": [scoring.profile_match(bprof, prof[v]) for v in pool]}
                for m, x in sc.items():
                    r = spearman(t, x)
                    if not np.isnan(r):
                        acc[m].append(r)
        print(f"{n:>9}" + "".join(f"{np.mean(acc[m]):>{w}.2f}" for m, w in (("raw", 12), ("pool", 15), ("ref", 11), ("pm", 15))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", choices=("tune", "holdout", "all"), default="tune")
    ap.add_argument("--only", help="comma-separated variant names")
    ap.add_argument("--text", action="store_true", help="board text ablation for the final method (all venues)")
    ap.add_argument("--pools", action="store_true", help="small-pool robustness check of centering (all venues)")
    args = ap.parse_args()
    if args.text:
        return text_ablation(load_ratings())
    if args.pools:
        return small_pools(load_ratings())
    keep = split_venues(args.subset)
    ratings = load_ratings()

    venues = [v for v in read_venues() if keep is None or v["venue_id"] in keep]
    print(f"fetching and embedding {len(venues)} venues x up to {MAX_PHOTOS} photos (in memory only)...")
    photos = venue_photo_embeddings(venues)
    print("photos per venue:", sorted({len(p) for p in photos.values()}))

    f, r = emb.embed_text(FOOD), emb.embed_text(ROOM)
    food_sim = lambda p: scoring.cosine(p, f) - scoring.cosine(p, r)
    ab = {w: board_inputs(w) for w in (1.0, 0.6, 0.3)}

    V = {
        "pm3 (baseline)":        dict(k=3),
        "dc3 (baseline)":        dict(k=3),
        "pm5":                   dict(k=5),
        "dc5":                   dict(k=5),
        "pm8":                   dict(k=8),
        "dc8":                   dict(k=8),
        "pm5 nofood":            dict(k=5, drop_food=True),
        "dc5 nofood":            dict(k=5, drop_food=True),
        "dc3 centered":          dict(k=3, center=True),
        "dc5 centered":          dict(k=5, center=True),
        "dc3 top2photos":        dict(k=3, top_photo=True),
        "dc5 top2photos":        dict(k=5, top_photo=True),
        "pm3 image-only board":  dict(k=3, w_img=1.0),
        "dc3 image-only board":  dict(k=3, w_img=1.0),
        "pm3 text-heavy board":  dict(k=3, w_img=0.3),
        "dc3 text-heavy board":  dict(k=3, w_img=0.3),
        "blend3 (pm+dc)":        dict(k=3, blend=True),
        "blend5 (pm+dc)":        dict(k=5, blend=True),
        "blend5 nofood":         dict(k=5, blend=True, drop_food=True),
        "blend5 centered nofood": dict(k=5, blend=True, drop_food=True, center=True),
    }
    only = set(args.only.split(",")) if args.only else None
    boards = list(ratings)
    ceil, rand = ceiling_and_random(ratings, keep)
    print(f"\nsubset={args.subset}  Spearman per board vs mean human score; mean over boards, then p@5 and NDCG means")
    print(f"{'variant':26}" + "".join(f"{b[:8]:>9}" for b in boards) + f"{'MEAN':>8}{'p@5':>6}{'ndcg':>7}")
    print(f"{'human ceiling (1 vs rest)':26}" + "".join(f"{ceil[b]:9.2f}" for b in boards) + f"{np.mean(list(ceil.values())):8.2f}"
          f"{'':6}")
    print(f"{'random (p@5 only)':26}" + " " * 9 * len(boards) + f"{'':8}{np.mean(list(rand.values())):6.2f}")
    for name, kw in V.items():
        if only and name not in only:
            continue
        sc = run_variant(name, photos, ab, food_sim, **kw)
        res = evaluate(sc, ratings, keep)
        print(f"{name:26}" + "".join(f"{res[b][0]:9.2f}" for b in boards)
              + f"{np.mean([x[0] for x in res.values()]):8.2f}{np.mean([x[1] for x in res.values()]):6.2f}"
              f"{np.mean([x[2] for x in res.values()]):7.3f}")


if __name__ == "__main__":
    main()
