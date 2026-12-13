# Scripts

Helpers to translate word lists and verify translation files. Format everywhere is `source;translation` (one pair per line, UTF-8).

Scripts: `translate.py` (translate), `verify_translation.py` (verify), `main.py` (pipeline: dedupe → translate → verify → publish), `remove_duplicates.py` (dedupe word lists).

## File-naming convention

Every dictionary pair/direction directory under `src/` (e.g. `src/en_pl/`, `src/pl_en/`, and any added later) uses the same two names:

| File | Who writes it | Notes |
| --- | --- | --- |
| `input.txt` | You (human) | Drop new words here (one per line). Local intake only — ignored via `src/.gitignore`. Never modified by the pipeline. |
| `input_dedup.txt` | `remove_duplicates.py` / `main.py` step 1 | Deduplicated + basically cleaned copy (whitespace trimmed, blank lines dropped, case-insensitive dedupe). Gitignored (`**/input_dedup.txt`) and **always regenerated fresh each run** — never edit it and never rely on a copy from a previous run. |

Legacy mapping: `temp_en.txt` → `src/en_pl/input.txt`, `temp_pl.txt` → `src/pl_en/input.txt`, `temp_en_dedup.txt` → `input_dedup.txt` (regenerated; the old copy was deleted), `temp_en_polish.txt` → `input_polish.txt`. The tracked `src/pl_en/temp_pl_english.txt` is a pre-convention translated file and is left as-is; new runs produce `input_<target-lang>.txt`, which `main.py` then publishes as `common_NNNN.csv`.

## Prerequisites

- Python 3.12+
- [Ollama](https://ollama.com) running locally with a translation model, e.g.:
  ```sh
  ollama run translategemma:12b-it-q4_K_M
  ```
- Install deps (from `scripts/`):
  ```sh
  uv sync
  # or: pip install ollama tqdm pydantic
  ```

## Quick use

Run from `scripts/`:

```sh
# 1. Translate a word list (one word per line) English -> Polish
uv run translate.py ../src/en_pl/input_dedup.txt English Polish --output ../src/en_pl/input_polish.txt
# Output defaults to <input>_<target-lang>.txt when --output is omitted.

# 2. Verify structure only (fast, no LLM)
uv run verify_translation.py ../src/en_pl/input_polish.txt

# 3. Verify structure + meaning with LLM
uv run verify_translation.py ../src/en_pl/input_polish.txt --llm --source_lang English --target_lang Polish

# 4. Full pipeline (dedupe input -> translate -> verify -> rename to common_NNNN.csv + update src/index.json)
#    Edit INPUT_FILE / SOURCE_LANG / TARGET_LANG at the top of main.py first.
#    Step 1 regenerates input_dedup.txt fresh from input.txt; the original input is never modified.
uv run main.py
```

With plain Python replace `uv run X.py` with `python X.py`.

#### Ollama connection

Both scripts use a shared client (`ollama_client.py`). If `OLLAMA_HOST` is a
*bind* address such as `0.0.0.0` (listen on all interfaces), the client
automatically connects to `127.0.0.1:11434` instead — connecting to `0.0.0.0`
itself fails on Windows. Custom hosts/ports (e.g. `192.168.1.10:11434`) are
passed through unchanged.

### Deduplicating a word list manually

`remove_duplicates.py` removes duplicate entries within one file. Entries are
matched on the source word (the first `;`-separated column, case-folded
by default); the first occurrence wins, surrounding whitespace is trimmed,
and blank lines are dropped.

```sh
# Writes input_dedup.txt next to input.txt (gitignored; regenerated every run)
uv run remove_duplicates.py ../src/en_pl/input.txt
# Custom output path, or overwrite the input itself (--in-place, atomic)
uv run remove_duplicates.py ../src/en_pl/input.txt -o ../src/en_pl/clean.txt
uv run remove_duplicates.py ../src/en_pl/input.txt --in-place
```

#### Global dictionary check

Add `--deep` to also skip words that already exist anywhere else in the
dictionary — not just in the current file. It recursively scans every
`.txt`/`.csv` word list under a directory (source words *and* translations,
e.g. English words from both `en_pl` and `pl_en` files) and drops input
entries already present there, so no word is ever translated twice:

```sh
# Scan the dictionary root explicitly
uv run remove_duplicates.py ../src/en_pl/input.txt --deep ../src
# Bare --deep defaults to the input file's grandparent directory
uv run remove_duplicates.py ../src/en_pl/input.txt --deep
```

`main.py` enables this by default via the `DEEP_CHECK` / `DICTIONARY_DIR`
config flags at the top of the file.

## Behavior

- `translate.py` dedupes input (order kept), translates word by word with a progress bar, writes `word;translation` lines incrementally (safe to interrupt), exit 1 on missing file / Ollama down.
- `remove_duplicates.py` dedupes within a single file: trims surrounding whitespace, skips blank lines, matches on the first `;`-separated column (case-folded unless `--case-sensitive`), keeps the first occurrence, and preserves all other characters verbatim. For the conventional `input.txt` it writes `input_dedup.txt` (freshly overwritten each run; a failed run deletes any stale copy). With `--deep` it additionally skips words already present in any word-list file under a directory (global dictionary check; intermediate `*_dedup.*` / `input_dedup.txt` copies are ignored). Exit 1 on missing file or if no new entries remain.
- `verify_translation.py` (no `--llm`) removes empty lines and lines without exactly one `;` or with an empty side, rewrites the file in place, and prints `Line N [reason]: content` for each removal. With `--llm` it additionally drops pairs the model rejects. Exit 0 = done (even if lines were removed), exit 1 = file missing / Ollama unreachable.
- `main.py` first deletes any stale `input_dedup.txt`, then regenerates it fresh from `input.txt` (`INPUT_FILE`) — file-local duplicates plus, when `DEEP_CHECK = True`, any word already present under `DICTIONARY_DIR` (`src/`) — then runs the full pipeline and publishes the result as `src/en_pl/common_NNNN.csv` (next free index) + appends it to `src/index.json`.
