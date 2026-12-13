"""Remove duplicate entries from a word-list file.

The pipeline's input files are plain word lists: one entry per line,
optionally followed by a semicolon and extra columns (e.g. a translation).
Only the source word (the first ';'-separated column) is used for
duplicate detection; the first occurrence always wins.

Lines are written back with surrounding whitespace trimmed (UTF-8), so
Polish characters and trailing semicolons are preserved; blank lines are
dropped.

File-naming convention: in every dictionary directory under ``src/``
(e.g. ``src/en_pl/``) the human-provided intake file is ``input.txt`` and
the file this script generates from it is ``input_dedup.txt`` (gitignored,
always regenerated fresh — never consumed as stale input).

With the global check (``--deep``), words that already exist anywhere
in the dictionary folders are skipped as well, so a new input file
never duplicates work already done elsewhere in the dictionary.
"""

import argparse
import os
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

# Files with this extension are considered word lists during the global scan.
WORDLIST_EXTENSIONS = {".txt", ".csv"}

# Per-dictionary-directory naming convention (see module docstring).
INPUT_FILENAME = "input.txt"
DEDUP_FILENAME = "input_dedup.txt"

# Header rows like "Name;ToName" (used by published CSVs) are ignored.
_HEADER_COLUMNS = {"name", "toname"}


def make_key(entry: str, case_sensitive: bool = False) -> str:
    """Return the dedup key for a single line.

    The key is the source word: everything before the first semicolon,
    with surrounding whitespace and a trailing semicolon stripped.
    """
    word = entry.strip().rstrip(";").split(";")[0].strip()
    if not case_sensitive:
        word = word.casefold()
    return word


def _is_header(line: str) -> bool:
    """True for header rows such as 'Name;ToName'."""
    columns = [c.strip().lower() for c in line.split(";")]
    return bool(columns) and all(c in _HEADER_COLUMNS for c in columns)


def collect_known_words(
    scan_root: str | Path,
    exclude: Iterable[str | Path] = (),
) -> set[str]:
    """Collect every word already present in word-list files under ``scan_root``.

    Recursively scans ``*.txt`` and ``*.csv`` files. Every ';'-column value
    (split further on commas) counts as a known word, so both source words
    and translations are covered — e.g. English words are picked up from
    ``en_pl`` files (first column) as well as from ``pl_en`` files (second
    column). Words are lowercased for case-insensitive matching.

    Args:
        scan_root: Directory to scan recursively.
        exclude: Files that must not contribute words (typically the input
            file being prepared and its output file).

    Returns:
        Set of known words, normalized (stripped, lowercased).
    """
    exclude_resolved = {Path(p).resolve() for p in exclude}
    known: set[str] = set()

    for path in sorted(Path(scan_root).rglob("*")):
        if not path.is_file() or path.suffix.lower() not in WORDLIST_EXTENSIONS:
            continue
        # Skip intermediate dedup copies produced by this script (incl. the
        # convention's input_dedup.txt): they mirror their source input, so
        # they add no new dictionary information.
        if path.name == DEDUP_FILENAME or path.stem.endswith("_dedup"):
            continue
        if path.resolve() in exclude_resolved:
            continue

        try:
            with open(path, "r", encoding="utf-8") as f:
                for line_no, line in enumerate(f):
                    if line_no == 0 and _is_header(line):
                        continue
                    for column in line.split(";"):
                        for token in column.split(","):
                            token = token.strip().casefold()
                            if token:
                                known.add(token)
        except (OSError, UnicodeDecodeError) as e:
            print(f"Warning: skipping unreadable file '{path}': {e}", file=sys.stderr)

    return known


def deduplicate_file(
    input_file: str | Path,
    output_file: str | Path | None = None,
    *,
    in_place: bool = False,
    case_sensitive: bool = False,
    scan_root: str | Path | None = None,
) -> Path:
    """Remove duplicate entries from a word-list file.

    Args:
        input_file: Path to the word-list file to process.
        output_file: Where to write the cleaned file. Ignored when
            ``in_place`` is True. Defaults to ``<stem>_dedup<suffix>``
            next to the input file — for the conventional ``input.txt``
            intake file that is ``input_dedup.txt``.
        in_place: Overwrite the input file with the cleaned content
            (performed atomically via a temporary file).
        case_sensitive: If True, only exact matches count as duplicates
            within the file. The global check is always case-insensitive.
        scan_root: If set, also skip entries whose word already exists in
            any word-list file under this directory (global dictionary
            check). The input and output files are excluded from the scan.

    Returns:
        Path to the cleaned file.

    Raises:
        FileNotFoundError: If the input file does not exist.
        ValueError: If the input file is empty.
    """
    input_path = Path(input_file)
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if in_place:
        output_path = input_path
    elif output_file is not None:
        output_path = Path(output_file)
    else:
        output_path = input_path.with_name(f"{input_path.stem}_dedup{input_path.suffix}")

    # Global check: collect words from the whole dictionary, but never from
    # the file being prepared or the file we are about to write, otherwise
    # every entry would count as "already known".
    known: set[str] = set()
    if scan_root is not None:
        known = collect_known_words(scan_root, exclude=(input_path, output_path))
        print(f"Global check: {len(known)} words already present in the dictionary.")

    seen: set[str] = set()
    kept_lines: list[str] = []
    duplicates = 0
    global_skips = 0

    # Read as raw lines (not csv) so kept lines are written back exactly
    # as they appeared, with no re-quoting or delimiter surprises.
    with open(input_path, "r", encoding="utf-8") as infile:
        for line in infile:
            key = make_key(line, case_sensitive)

            # Skip blank lines and entries without a source word.
            if not key:
                continue

            if key in seen:
                duplicates += 1
            elif key.casefold() in known:
                global_skips += 1
            else:
                seen.add(key)
                # Basic cleaning: trim surrounding whitespace (blank lines
                # already dropped above via the empty key).
                kept_lines.append(line.strip() + "\n")

    if not kept_lines:
        # Never leave a stale dedup file behind to be consumed by a later run.
        if not in_place and output_path.resolve() != input_path.resolve():
            output_path.unlink(missing_ok=True)
        raise ValueError(f"Input file contains no new entries: {input_path}")

    if in_place:
        # Atomic replace so an interrupted run can never leave a truncated file.
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", dir=output_path.parent,
            prefix=output_path.name, suffix=".tmp", delete=False,
        ) as tmp:
            tmp.writelines(kept_lines)
        os.replace(tmp.name, output_path)
    else:
        with open(output_path, "w", encoding="utf-8", newline="") as outfile:
            outfile.writelines(kept_lines)

    print(f"Removed {duplicates} duplicate(s) within the file.")
    if known:
        print(f"Skipped {global_skips} word(s) already present in the dictionary.")
    print(f"{len(kept_lines)} unique entries kept.")
    print(f"Cleaned file written to: {output_path}")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Remove duplicate entries from a word-list file "
                    "(duplicates are matched on the first ';'-separated column)."
    )
    parser.add_argument("input", help="Path to the word-list file to clean.")
    parser.add_argument("-o", "--output",
                        help="Output path (default: <input>_dedup.<ext>; "
                             "input.txt -> input_dedup.txt).")
    parser.add_argument("--in-place", action="store_true",
                        help="Overwrite the input file instead of writing a copy.")
    parser.add_argument("--case-sensitive", action="store_true",
                        help="Treat entries differing only in case as distinct.")
    parser.add_argument("--deep", nargs="?", const=True, default=None, metavar="DIR",
                        help="Also skip words already present in any .txt/.csv under DIR "
                             "(global dictionary check). Without a value, DIR defaults "
                             "to the input file's parent directory's parent.")
    args = parser.parse_args()

    if args.output and args.in_place:
        parser.error("--output cannot be combined with --in-place.")

    # Bare --deep flag: fall back to the dictionary root (src/), i.e. the
    # parent of the folder containing the input file.
    scan_root: str | None
    if args.deep is True:
        scan_root = str(Path(args.input).resolve().parent.parent)
    else:
        scan_root = args.deep

    try:
        deduplicate_file(
            args.input,
            args.output,
            in_place=args.in_place,
            case_sensitive=args.case_sensitive,
            scan_root=scan_root,
        )
    except (FileNotFoundError, ValueError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
