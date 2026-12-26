# Deterministic fixtures for Lab 1: workspace/input plus two session files.
# Usage (from the root): python -m lab1.scripts.make_fixtures --reset

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = LAB_DIR / "evidence"
MAX_BYTES = 20 * 1024

MARKER_TEXT = "NOTE: learning-rate warmup lasted 4000 steps before the first decay."

KNIFE_SKILLS = """Knife skills for home cooks

A sharp knife is safer than a dull one because it needs less force.

The claw grip: curl the fingertips of the guiding hand inward and let the knuckles guide the blade.
The rock chop: keep the tip on the board and rock the heel down through herbs.
Dicing an onion: halve it through the root, slice horizontally, then vertically, then across.

Hone the blade before each session and sharpen it on a whetstone a few times a year.
"""


def _doc(path: str, topic, kind: str, text: str) -> dict:
    return {"path": path, "topic": topic, "kind": kind, "text": text}


def _long_report() -> tuple[str, int]:
    lines = [
        "# Distributed training report",
        "",
        "Synthetic log used to test head, tail, grep and line-range reads.",
        "",
    ]
    marker_line = 0
    for i in range(1, 241):
        loss = 2.5 / (1 + i / 20)
        lines.append(
            f"[{i:04d}] worker={i % 8} step={i * 50} loss={loss:.4f} grad_norm={1.0 + (i % 7) * 0.05:.2f}"
        )
        if i == 137:
            lines.append(MARKER_TEXT)
            marker_line = len(lines)
    return "\n".join(lines) + "\n", marker_line


def _input_docs() -> tuple[list[dict], int]:
    long_text, marker_line = _long_report()
    docs = [
        _doc("attention_is_all_you_need_summary.md", "machine_learning", "normal",
             """# Attention Is All You Need: summary

The Transformer replaces recurrence with self-attention. Each token builds a query, a key and a value vector; attention weights are the softmax of scaled dot products between queries and keys.

## Key ideas
- Multi-head attention lets the model look at several relationships at once.
- Positional encodings inject word order, because attention itself is order-agnostic.
- Training is parallel across the sequence, which makes it much faster than an RNN.

## Why it matters
Almost every modern language model, including GPT-style decoders and BERT-style encoders, is a Transformer variant.
"""),
        _doc("gradient_descent_basics.txt", "machine_learning", "normal",
             """Gradient descent \u2014 basics

Gradient descent is an iterative method for minimizing a loss function. At every step the parameters move against the gradient: w = w - lr * grad.

Important notes:
1. A learning rate that is too large makes training diverge; one that is too small makes convergence very slow.
2. The stochastic variant (SGD) computes the gradient on a mini-batch; the added noise helps escape poor local minima.
3. Adaptive methods such as Adam tune the step size for every parameter separately.
"""),
        _doc("overfitting_and_regularization.md", "machine_learning", "normal",
             """# Overfitting and regularization

A model overfits when it memorizes noise in the training set and performs worse on validation data.

## Common remedies
- L2 weight decay penalizes large weights.
- Dropout randomly disables neurons during training.
- Early stopping halts training when the validation loss stops improving.
- More data and data augmentation usually help more than any trick.

Always compare training and validation curves before changing the architecture.
"""),
        _doc("borscht_recipe.txt", "cooking", "normal",
             """Borscht recipe

Ingredients: 2 beets, 300 g cabbage, 3 potatoes, 1 carrot, 1 onion, 2 tbsp tomato paste, 500 g beef brisket, garlic, a bay leaf, sour cream for serving.

Method:
1. Simmer a stock from the brisket for about 1.5 hours.
2. Saut\u00e9 the onion, carrot and beets, then add tomato paste and a splash of vinegar to keep the colour.
3. Add potatoes to the stock, the cabbage after 10 minutes, then the saut\u00e9ed vegetables.
4. Cook 15 more minutes, add garlic and the bay leaf, and let it rest.

Serve with sour cream and dark rye bread.
"""),
        _doc("sourdough_bread_guide.md", "cooking", "normal",
             """# Sourdough bread guide

Sourdough uses a wild yeast starter instead of commercial yeast.

## Basic schedule
1. Feed the starter 8 hours before mixing.
2. Mix 500 g flour, 350 g water, 100 g active starter and 10 g salt.
3. Fold the dough every 30 minutes during a 4-hour bulk fermentation.
4. Shape, then proof in the fridge overnight.
5. Bake at 240 C in a covered Dutch oven for 20 minutes, then uncovered for 25 minutes.

A hot oven and steam in the first minutes give the crust its crackle.
"""),
        _doc("knife_skills.txt", "cooking", "normal", KNIFE_SKILLS),
        _doc("trip_to_kyoto_plan.md", "travel", "normal",
             """# Trip to Ky\u014dto: plan

Dates: 4 days in late November, when the maple leaves turn red.

## Itinerary
- Day 1: Fushimi Inari shrine at sunrise, then Nishiki Market for lunch.
- Day 2: Arashiyama bamboo grove and the Tenryu-ji garden.
- Day 3: Kinkaku-ji and Ryoan-ji, evening walk in Gion.
- Day 4: Day trip to Nara to see the deer and Todai-ji.

## Logistics
Buy an IC card for trains and buses. Book accommodation near Kyoto Station for easy transfers.
"""),
        _doc("transsib_diary.txt", "travel", "normal",
             """Trans-Siberian diary

Day 1. Moscow to Kazan. The train left in the evening; four of us share the compartment. The attendant brought tea in glass holders.
Day 3. Yekaterinburg. We stepped onto the platform for twenty minutes and bought pies from local grandmothers.
Day 5. We passed Lake Baikal. The lake is visible for almost an hour and the water was remarkably clear (\u221215 \u00b0C outside).
Day 7. Vladivostok. The last station; the square in front of it smells of the sea.

Conclusion: for a trip like this, bring more books and fewer clothes.
"""),
        _doc("packing_checklist.md", "travel", "normal",
             """# Packing checklist

- [ ] Passport and a photocopy stored separately
- [ ] Travel insurance policy number
- [ ] Universal power adapter and a power bank
- [ ] Comfortable walking shoes
- [ ] Rain jacket
- [ ] Offline maps downloaded
- [ ] Small first-aid kit

Tip: pack clothes in packing cubes by day to find things faster.
"""),
        _doc("team_a/notes.md", "machine_learning", "duplicate_name",
             """# Team A notes

Hyperparameter search for the classifier:
- Random search over learning rate (1e-5 to 1e-2, log scale) beat grid search with the same budget.
- Best run: learning rate 3e-4, batch size 64, weight decay 0.01, validation F1 0.87.
- TODO: try cosine learning-rate schedule and label smoothing.
"""),
        _doc("team_b/notes.md", "cooking", "duplicate_name",
             """# Team B notes

Menu planning for the weekend dinner:
- Starter: roasted tomato soup with basil.
- Main: mushroom risotto, stir the rice slowly and add the stock ladle by ladle.
- Dessert: lemon tart, bake the crust blind for 15 minutes.
- TODO: buy arborio rice and fresh thyme.
"""),
        _doc("meeting notes 2026.md", ["machine_learning", "cooking"], "ambiguous",
             """# Weekly sync, 14 December

Idea: build a recipe recommender. Use a small neural network to predict whether a user will like a dish from its ingredients, then suggest a weekly menu.

Open question: is this a machine learning project or a cooking project? Decide who owns it before the next meeting.
"""),
        _doc("empty.txt", None, "empty", ""),
        _doc("long_report.md", "machine_learning", "long", long_text),
        _doc("copy_of_knife_skills.txt", "cooking", "duplicate_content", KNIFE_SKILLS),
    ]
    return docs, marker_line


def _session_docs() -> list[dict]:
    return [
        _doc("lisbon_weekend.md", "travel", "session_existing_topic",
             """# Lisbon weekend

Friday: arrive, tram 28 through Alfama, pastel de nata at Pasteis de Belem.
Saturday: Sintra day trip, Pena Palace and the Moorish Castle.
Sunday: LX Factory market, sunset at the Miradouro da Senhora do Monte.
"""),
        _doc("monthly_budget.md", "personal_finance", "session_new_topic",
             """# Monthly budget

Income: 3000. Rent: 1100. Groceries: 400. Transport: 120. Savings target: 20 percent of income.

Rule of thumb: 50 percent needs, 30 percent wants, 20 percent savings. Review subscriptions every quarter and cancel unused ones.
"""),
    ]


def build(workspace: Path, session_dir: Path) -> dict:
    """Write all fixtures and return a manifest (no absolute paths inside)."""
    input_dir = workspace / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    session_dir.mkdir(parents=True, exist_ok=True)
    input_docs, marker_line = _input_docs()

    entries = []
    for scope, root, docs in (("input", input_dir, input_docs), ("session", session_dir, _session_docs())):
        for d in docs:
            data = d["text"].encode("utf-8")
            if len(data) > MAX_BYTES:
                raise ValueError(f"{d['path']} exceeds {MAX_BYTES} bytes")
            target = root / d["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            entries.append({
                "scope": scope,
                "path": d["path"],
                "topic": d["topic"],
                "kind": d["kind"],
                "bytes": len(data),
                "lines": d["text"].count("\n"),
                "sha256": hashlib.sha256(data).hexdigest(),
            })
    entries.sort(key=lambda e: (e["scope"], e["path"]))

    facts = [
        {"path": "team_a/notes.md", "question": "What validation F1 did the best run reach?", "answer": "0.87"},
        {"path": "borscht_recipe.txt", "question": "How many beets does the borscht recipe need?", "answer": "2"},
        {"path": "long_report.md", "question": "How many steps did the learning-rate warmup last?",
         "answer": "4000", "line": marker_line},
    ]
    return {"files": entries, "facts": facts}


def _inside_lab(path: Path) -> None:
    path.resolve().relative_to(LAB_DIR)


def _reset(workspace: Path, session_dir: Path) -> None:
    targets = [workspace / "input", workspace / "data", session_dir]
    for p in targets:
        _inside_lab(p)
    for p in targets:
        if p.exists():
            shutil.rmtree(p)
    catalog = workspace / "catalog.json"
    _inside_lab(catalog)
    if catalog.exists():
        catalog.unlink()


def _write_evidence(manifest: dict, workspace: Path, session_dir: Path) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / "fixtures_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = []
    for scope, root in (("workspace/input", workspace / "input"), ("session_files", session_dir)):
        for p in sorted(root.rglob("*")):
            if p.is_file():
                lines.append(f"{scope}/{p.relative_to(root).as_posix()}  ({p.stat().st_size} B)")
    (EVIDENCE_DIR / "fixtures_tree.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", type=Path, default=LAB_DIR / "workspace")
    ap.add_argument("--session-dir", type=Path, default=LAB_DIR / "session_files")
    ap.add_argument("--reset", action="store_true", help="wipe input/, data/, catalog.json and session files first")
    args = ap.parse_args()

    input_dir = args.workspace / "input"
    if input_dir.exists() and any(input_dir.rglob("*")) and not args.reset:
        print("workspace/input is not empty; use --reset to recreate fixtures", file=sys.stderr)
        return 1
    if args.reset:
        _reset(args.workspace, args.session_dir)
    manifest = build(args.workspace, args.session_dir)
    _write_evidence(manifest, args.workspace, args.session_dir)
    n_in = sum(1 for e in manifest["files"] if e["scope"] == "input")
    print(f"fixtures ready: {n_in} input files, {len(manifest['files']) - n_in} session files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def regenerate(workspace: Path, session_dir: Path) -> dict:
    """Reset input/data/catalog and session files, then rebuild the fixtures."""
    _reset(workspace, session_dir)
    return build(workspace, session_dir)
