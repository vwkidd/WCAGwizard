import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, Iterable, List, Optional

DATA_PATH = Path(__file__).with_name("data").joinpath("wcag_data.json")


def load_guidelines() -> Dict[str, Dict]:
    try:
        with DATA_PATH.open(encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise SystemExit(
            f"WCAG data file missing. Expected to find {DATA_PATH}.\n"
            "Run the data build script or re-install the repository."
        ) from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"The data file at {DATA_PATH} is not valid JSON.") from exc


WCAG_GUIDELINES = load_guidelines()


def sort_key(value: str):
    return tuple(int(part) for part in value.split("."))


SLUG_INDEX = {info["slug"]: number for number, info in WCAG_GUIDELINES.items()}
NAME_INDEX = {info["name"].lower(): number for number, info in WCAG_GUIDELINES.items()}
PRINCIPLE_NAME_TO_NUM: Dict[str, str] = {}

for info in WCAG_GUIDELINES.values():
    principle = info.get("principle") or {}
    num = principle.get("num")
    name = principle.get("name")
    if num:
        PRINCIPLE_NAME_TO_NUM.setdefault(num, num)
    if num and name:
        PRINCIPLE_NAME_TO_NUM.setdefault(name.lower(), num)


ID_PATTERN = re.compile(r"\d+")
SLUG_PATTERN = re.compile(r"[^a-z0-9]+")


def normalize_guideline_id(text: str) -> Optional[str]:
    digits = ID_PATTERN.findall(text)
    if len(digits) >= 3:
        return ".".join(digits[:3])
    cleaned = text.strip()
    return cleaned or None


def slugify(value: str) -> str:
    slug = SLUG_PATTERN.sub("-", value.lower()).strip("-")
    return slug


def resolve_guideline(identifier: str) -> Optional[str]:
    normalized = normalize_guideline_id(identifier)
    if normalized and normalized in WCAG_GUIDELINES:
        return normalized

    slug_candidate = slugify(identifier)
    if slug_candidate in SLUG_INDEX:
        return SLUG_INDEX[slug_candidate]

    lowered = identifier.strip().lower()
    return NAME_INDEX.get(lowered)


def print_guideline_info(number: str) -> None:
    guideline = WCAG_GUIDELINES.get(number)
    if not guideline:
        print(f"\nGuideline '{number}' not found. Please enter a valid success criterion.\n")
        return

    principle = guideline.get("principle", {})
    guideline_meta = guideline.get("guideline", {})

    print(
        f"\n--- Success Criterion {number}: {guideline['name']} (Level {guideline['level']}) ---"
    )
    print(
        f"Principle {principle.get('num', '?')} - {principle.get('name', 'Unknown')} | "
        f"Guideline {guideline_meta.get('num', '?')} - {guideline_meta.get('name', 'Unknown')}"
    )
    print(f"Introduced in WCAG {guideline.get('version', '2.0')}")

    summary = guideline.get("summary")
    if summary:
        print("\nSummary:")
        print(summary)

    details = guideline.get("details") or []
    if details:
        print("\nKey Points:")
        for detail in details:
            print(f"- {detail}")

    print("\nHelpful References:")
    print(f"- Understanding: {guideline['understanding_url']}")
    print(f"- How to Meet: {guideline['how_to_meet_url']}\n")


def print_available_guidelines() -> None:
    numbers = sorted(WCAG_GUIDELINES.keys(), key=sort_key)
    line: List[str] = []
    for idx, number in enumerate(numbers, 1):
        line.append(number)
        if idx % 8 == 0:
            print(", ".join(line))
            line = []
    if line:
        print(", ".join(line))


def handle_single_lookup(argument: str) -> None:
    resolved = resolve_guideline(argument)
    if not resolved:
        print(
            f"Could not resolve '{argument}'. Enter a success criterion number like 1.1.1 "
            "or use the interactive prompt."
        )
        return
    print_guideline_info(resolved)


def summarize_results(numbers: Iterable[str], limit: Optional[int] = None) -> None:
    ordered = list(numbers)
    if not ordered:
        print("No matching success criteria found.")
        return
    print(f"Found {len(ordered)} matching success criteria:\n")
    for idx, number in enumerate(ordered, 1):
        info = WCAG_GUIDELINES[number]
        print(f"{number} ({info['level']}): {info['name']}")
        if limit and idx >= limit:
            remaining = len(ordered) - idx
            if remaining > 0:
                print(f"...and {remaining} more. Refine your query to narrow the list.")
            break


def filter_guidelines(level: Optional[str] = None, principle: Optional[str] = None) -> List[str]:
    target_level = level.upper() if level else None
    target_principle = None
    if principle:
        candidate = principle.strip().lower()
        target_principle = PRINCIPLE_NAME_TO_NUM.get(candidate, candidate.strip("."))

    filtered: List[str] = []
    for number, info in WCAG_GUIDELINES.items():
        if target_level and info.get("level", "").upper() != target_level:
            continue
        if target_principle:
            principle_info = info.get("principle") or {}
            if principle_info.get("num") != target_principle:
                continue
        filtered.append(number)
    return sorted(filtered, key=sort_key)


def compute_match_score(term: str, info: Dict) -> float:
    term_lower = term.lower()
    haystacks = [
        info["number"],
        info.get("name", ""),
        info.get("summary", ""),
        " ".join(info.get("details") or []),
        info.get("slug", ""),
        (info.get("principle") or {}).get("name", ""),
        (info.get("guideline") or {}).get("name", ""),
    ]
    scores = []
    for text in haystacks:
        text_lower = text.lower()
        if term_lower and term_lower in text_lower:
            scores.append(1.0)
        elif text_lower:
            scores.append(SequenceMatcher(None, term_lower, text_lower).ratio())
    return max(scores) if scores else 0.0


def search_guidelines(term: str, limit: Optional[int] = 10) -> List[str]:
    scored = []
    for number, info in WCAG_GUIDELINES.items():
        score = compute_match_score(term, info)
        if score >= 0.4:
            scored.append((score, number))
    scored.sort(key=lambda item: (-item[0], sort_key(item[1])))
    trimmed = scored if limit is None else scored[:limit]
    return [number for _, number in trimmed]


def interactive_help() -> None:
    print(
        "\nBasics:\n"
        "- Type a number like '1.1.1' or a name like 'non-text content' to view details.\n"
        "- 'list' prints every success criterion number in order.\n"
        "- 'exit' or Ctrl+D leaves the tool.\n"
        "\nAdvanced Commands:\n"
        "- 'search <term>' fuzzy-searches titles, summaries, and details.\n"
        "- 'level <A|AA|AAA>' filters by conformance level.\n"
        "- 'principle <1|2|3|4 or name>' filters by WCAG principle.\n"
        "- 'help' reprints this message."
    )


def interactive_loop() -> None:
    print("Enter a WCAG 2.x success criterion number (e.g., 1.1.1).")
    print("Type 'help' for available commands.")
    while True:
        try:
            user_input = input("\nGuideline: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_input:
            continue

        lowered = user_input.lower()
        if lowered in {"exit", "quit"}:
            break
        if lowered == "list":
            print_available_guidelines()
            continue
        if lowered.startswith("search "):
            term = user_input[7:].strip()
            if term:
                summarize_results(search_guidelines(term, limit=15))
            else:
                print("Usage: search <term>")
            continue
        if lowered.startswith("level "):
            level = user_input[6:].strip()
            if level:
                summarize_results(filter_guidelines(level=level))
            else:
                print("Usage: level <A|AA|AAA>")
            continue
        if lowered.startswith("principle "):
            principle = user_input[10:].strip()
            if principle:
                summarize_results(filter_guidelines(principle=principle))
            else:
                print("Usage: principle <1|2|3|4 or name>")
            continue
        if lowered == "help":
            interactive_help()
            continue

        resolved = resolve_guideline(user_input)
        if resolved:
            print_guideline_info(resolved)
        else:
            print(f"'{user_input}' did not match any success criterion. Try again or type 'help'.")


def parse_args():
    parser = argparse.ArgumentParser(description="Query WCAG success criteria.")
    parser.add_argument("query", nargs="*", help="Success criterion number or name.")
    parser.add_argument("--search", metavar="TERM", help="Fuzzy search term.")
    parser.add_argument("--level", metavar="LEVEL", help="Filter by level (A, AA, AAA).")
    parser.add_argument(
        "--principle", metavar="PRINCIPLE", help="Filter by principle number or principle name."
    )
    parser.add_argument("--list", action="store_true", help="List all success criterion numbers.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.list:
        print_available_guidelines()
        return
    if args.search:
        summarize_results(search_guidelines(args.search, limit=None))
        return
    if args.level or args.principle:
        summarize_results(filter_guidelines(level=args.level, principle=args.principle))
        return
    if args.query:
        handle_single_lookup(" ".join(args.query))
        return
    interactive_loop()


if __name__ == "__main__":
    main()
