"""Orchestrator: xlsx -> data/raw.json -> validation -> data/vocabulary.json
-> dist/english-vocabulary.html

Usage:
    python run.py                      uses the most recently modified .xlsx in the parent folder
    python run.py "path/to/file.xlsx"
    python run.py --no-review          only lists the warnings, without asking about them
    python run.py --strict             does not build the HTML if there are errors
    python run.py --open               opens the HTML when finished

By default, every new warning is shown one at a time so that you can decide
whether to accept it (accepted warnings are stored in config/accepted.json).
"""
import argparse
import glob
import json
import os
import sys
from datetime import date

from src.builder import build
from src.parser import parse
from src.render import render
from src.validator import ERROR, split_accepted, validate

ROOT = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(ROOT, "config", "settings.json")
ACCEPTED = os.path.join(ROOT, "config", "accepted.json")
TEMPLATE = os.path.join(ROOT, "templates", "english-vocabulary.html")
DATA = os.path.join(ROOT, "data")
DIST = os.path.join(ROOT, "dist")

for stream in (sys.stdout, sys.stderr):      # Windows consoles + IPA symbols
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def find_xlsx():
    parent = os.path.dirname(ROOT)
    files = [f for f in glob.glob(os.path.join(parent, "*.xlsx"))
             if not os.path.basename(f).startswith(("~$", ".~lock"))]
    if not files:
        sys.exit(f"No .xlsx file found in {parent}. Pass the path: python run.py file.xlsx")
    return max(files, key=os.path.getmtime)


def review(issues, accepted_doc):
    pending = [i for i in issues if i.acceptable]
    if not pending:
        return
    print(f"\n{len(pending)} warnings to review. [a] accept   [Enter] skip   [q] stop reviewing\n")
    for n, issue in enumerate(pending, 1):
        print(f"--- {n}/{len(pending)} ---")
        print(issue.render())
        try:
            answer = input("Accept? [a/Enter/q] ").strip().lower()
        except EOFError:
            break
        if answer == "q":
            break
        if answer == "a":
            note = input("Optional note (Enter for none): ").strip()
            accepted_doc["accepted"][issue.id] = {
                "fingerprint": issue.fingerprint,
                "date": date.today().isoformat(),
                "note": note,
            }
            save_json(ACCEPTED, accepted_doc)
            print("  saved in config/accepted.json")
        print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xlsx", nargs="?", help="the .xlsx file (default: the most recent one in the parent folder)")
    ap.add_argument("--no-review", action="store_true", help="list the warnings without asking about them")
    ap.add_argument("--strict", action="store_true", help="do not build the HTML if there are errors")
    ap.add_argument("--open", action="store_true", help="open the HTML when finished")
    ap.add_argument("--show-accepted", action="store_true", help="also show warnings already accepted")
    args = ap.parse_args()

    settings = load_json(SETTINGS, {})
    accepted_doc = load_json(ACCEPTED, {"accepted": {}})
    accepted_doc.setdefault("accepted", {})

    xlsx = os.path.abspath(args.xlsx) if args.xlsx else find_xlsx()
    print(f"1/4 Reading {xlsx}")
    raw = parse(xlsx, settings)
    save_json(os.path.join(DATA, "raw.json"), raw)
    total = sum(len(s["rows"]) for s in raw["sheets"])
    print(f"    {len(raw['sheets'])} categories, {total} rows -> data/raw.json")

    print("2/4 Validating")
    issues = validate(raw, settings)
    visible, hidden, stale = split_accepted(issues, accepted_doc["accepted"])
    order = lambda i: (i.severity != ERROR, i.code, i.id)
    visible.sort(key=order)
    shown = sorted(issues, key=order) if args.show_accepted else visible
    report = "\n\n".join(i.render() for i in shown)
    with open(os.path.join(DATA, "validation-report.txt"), "w", encoding="utf-8") as f:
        f.write(report + "\n")
    errors = [i for i in visible if i.severity == ERROR]
    warnings_ = [i for i in visible if i.severity != ERROR]
    interactive = not args.no_review and sys.stdin.isatty()

    if errors:                       # errors cannot be accepted: always listed
        print("\n" + "\n\n".join(i.render() for i in errors))
    if warnings_ and not interactive:
        print("\n" + "\n\n".join(i.render() for i in warnings_))
    print(f"\n    {len(errors)} errors, {len(warnings_)} warnings, {len(hidden)} accepted (hidden)"
          " -> data/validation-report.txt")
    if stale:
        print(f"    {len(stale)} entries in config/accepted.json no longer match anything"
              f" (the data changed or was fixed): {', '.join(stale)}")
    if interactive:
        review(warnings_, accepted_doc)

    if errors and args.strict:
        sys.exit("\nThere are errors and --strict was used: the HTML has not been built.")

    print("3/4 Building data/vocabulary.json")
    vocabulary = build(raw, settings)
    save_json(os.path.join(DATA, "vocabulary.json"), vocabulary)
    print(f"    {vocabulary['meta']['count']} entries")

    print("4/4 Generating dist/english-vocabulary.html")
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, "english-vocabulary.html")
    render(vocabulary, TEMPLATE, out)
    print(f"    done: {out}")
    if args.open:
        import webbrowser
        webbrowser.open("file://" + out.replace(os.sep, "/"))


if __name__ == "__main__":
    main()
