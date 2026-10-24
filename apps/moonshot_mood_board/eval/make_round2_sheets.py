"""Write the blank round-2 rating sheet: new venues (venues_round2.csv) on all 5 boards, round-1 venues on the 2 new boards.

Same columns as round 1, so compare/stacking works the same. Only Place IDs and Maps links are used.
Writes sheets/round2/rating_scores_round2.csv (committed, blank) and, if openpyxl is installed,
sheets/round2/rating_scores_round2.xlsx (Instructions, Boards with the images, Scores with a 1-5 dropdown; not committed).

Run from this folder:  python make_round2_sheets.py
"""
import csv
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "sheets" / "round2"
IMAGES = HERE.parent / "data" / "moodboard_images"
MAPS = "https://www.google.com/maps/search/?api=1&query=venue&query_place_id={}"
HEADER = ["rater", "board_id", "venue_id", "maps_link", "score_1_to_5"]


def read(name):
    with open(HERE / name, newline="") as f:
        return list(csv.DictReader(f))


def rows():
    old, new = read("venues.csv"), read("venues_round2.csv")
    link = {v["venue_id"]: MAPS.format(v["place_id"]) for v in old + new}
    boards = json.loads((HERE / "boards.json").read_text()) + json.loads((HERE / "boards_round2.json").read_text())
    out = []
    for b in boards:
        ids = [v["venue_id"] for v in new] + ([] if b["board_id"] in ("romantic", "nightlife", "casual") else [v["venue_id"] for v in old])
        random.Random("r2-" + b["board_id"]).shuffle(ids)
        out += [["", b["board_id"], vid, link[vid], ""] for vid in ids]
    return out, boards


def write_xlsx(data, boards):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XlImage
    from openpyxl.styles import Font
    from openpyxl.worksheet.datavalidation import DataValidation
    from PIL import Image

    wb = Workbook()
    ws = wb.active
    ws.title = "Instructions"
    for i, line in enumerate([
        "Rate how well each venue fits each board's vibe.",
        "1. Put your name in the rater column (every row) of the Scores sheet.",
        "2. Open the Boards sheet: look at a board's images and read its sentence.",
        "3. In Scores, open each maps_link, look through the venue's photos on Google Maps, and give a 1-5 score",
        "   (1 = wrong vibe, 5 = exactly this vibe). Judge the look and feel from the photos, not the food, price or rating.",
        "4. Work alone; do not look at others' scores. Rows are shuffled per board.",
    ], start=1):
        ws.cell(i, 1, line)
    ws.column_dimensions["A"].width = 120

    bs = wb.create_sheet("Boards")
    bs.column_dimensions["A"].width = 14
    row = 1
    for b in boards:
        bs.cell(row, 1, b["board_id"]).font = Font(bold=True)
        bs.cell(row, 2, b["text"])
        row += 1
        for k, name in enumerate(b["images"]):
            with Image.open(IMAGES / name) as im:
                w, h = im.size
            img = XlImage(str(IMAGES / name))
            img.width, img.height = 260, int(260 * h / w)
            bs.add_image(img, f"{'BCD'[k]}{row}")
        row += 14

    sc = wb.create_sheet("Scores")
    sc.append(HEADER)
    for r in data:
        sc.append(r)
    for col, width in zip("ABCDE", (14, 12, 10, 90, 16)):
        sc.column_dimensions[col].width = width
    dv = DataValidation(type="whole", operator="between", formula1=1, formula2=5, allow_blank=True,
                        showErrorMessage=True, error="Enter a whole number from 1 to 5.")
    sc.add_data_validation(dv)
    dv.add(f"E2:E{len(data) + 1}")
    sc.freeze_panes = "A2"
    wb.save(OUT / "rating_scores_round2.xlsx")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data, boards = rows()
    with open(OUT / "rating_scores_round2.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(data)
    print("wrote", len(data), "rows to", OUT / "rating_scores_round2.csv")
    try:
        write_xlsx(data, boards)
        print("wrote", OUT / "rating_scores_round2.xlsx")
    except ImportError:
        print("openpyxl/Pillow not installed: skipped the xlsx (csv is enough)")


if __name__ == "__main__":
    main()
