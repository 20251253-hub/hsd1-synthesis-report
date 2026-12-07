"""Draw the candidate structures and benchmark comparison from their source records."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from rdkit import Chem
from rdkit.Chem import Draw

from prepare import EXP, ROOT, read, rows


def benchmark_figure(output):
    panels = []
    for key, title, color in (("bert", "Yield-BERT · Buchwald–Hartwig", "#245a83"),
                              ("drfp", "DRFP-RF · AstraZeneca ELN", "#854a32")):
        runs = rows(EXP/f"benchmark_{key}.csv")
        if key == "bert":
            runs = [r for r in runs if r["split"].startswith("FullCV")]
        else:
            runs = [r for r in runs if r["training_variant"] == "repository"]
        paired = read(EXP/f"input_sensitivity_{key}.json")
        if len({r["split"] for r in runs}) != 10 or len(runs) != 10:
            raise ValueError(f"Expected ten distinct held-out splits for {key}")
        panels.append((title, color, [float(r["mae_points"]) for r in runs],
                       [paired[k]["mae_points"] for k in ("complete_inputs", "reactants_only")],
                       paired["paired_rows"]))
    maximum = 5 * math.ceil(max(max(splits + bars) for _, _, splits, bars, _ in panels) / 5)
    fonts = Path(__file__).resolve().parents[1]/"assets/fonts"
    standard = ImageFont.truetype(str(fonts/"NanumGothic-Regular.ttf"), 27)
    bold = ImageFont.truetype(str(fonts/"NanumGothic-Bold.ttf"), 31)
    canvas = Image.new("RGB", (1640, 580), "white")
    pen = ImageDraw.Draw(canvas)
    pen.text((42, 16), "평균 절대 오차 (%p)", font=standard, fill="#263d49")
    for panel, (title, color, splits, bars, count) in enumerate(panels):
        left = 70 + 818 * panel
        right = left + 700
        pen.text((left + 355, 76), title, font=bold, anchor="mm", fill="#263d49")
        for tick in range(0, maximum + 1, 5):
            height = 440 - 300 * tick / maximum
            pen.line((left, height, right, height), fill="#d2dde0", width=2)
            pen.text((left - 12, height), str(tick), font=standard, anchor="rm", fill="#405766")
        for index, value in enumerate(splits):
            x, y = left + 63 + 12 * index, 440 - 300 * value / maximum
            pen.ellipse((x-6, y-6, x+6, y+6), fill=color)
        for x, value, fill in zip((left+350, left+580), bars, (color, "#8b9da6")):
            y = 440 - 300 * value / maximum
            pen.rectangle((x-51, y, x+51, 439), fill=fill)
            pen.text((x, y-7), f"{value:.2f}", font=standard, anchor="mb", fill="#263d49")
        for x, label in zip((left+117, left+350, left+580), ("시험 분할 10개", "전체 입력", "조건 생략")):
            pen.text((x, 470), label, font=standard, anchor="mm", fill="#263d49")
        pen.text((left+465, 531), f"같은 시험 반응 {count}건에서 입력 비교", font=standard, anchor="mm", fill="#405766")
    canvas.save(output)


def main():
    folder = ROOT/"report/figures"
    folder.mkdir(parents=True, exist_ok=True)
    candidates = rows(EXP/"finalists.csv")
    Draw.MolsToGridImage([Chem.MolFromSmiles(c["smiles"]) for c in candidates],
                         legends=[c["id"] for c in candidates], molsPerRow=3,
                         subImgSize=(480, 324)).save(folder/"candidate_structures.png")
    benchmark_figure(folder/"validation_errors.png")


if __name__ == "__main__":
    main()
