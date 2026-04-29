"""
Split `check_progress.csv` into two CSV files by `registered` value.

Inputs:
    - check_progress.csv (must contain a `registered` column)

Outputs:
    - check_progress_registered_true.csv
    - check_progress_registered_false.csv
"""

from __future__ import annotations

import csv
from pathlib import Path


def _parse_registered(value: str | None) -> bool:
    """
    Parse a registered value from CSV into a boolean.

    Args:
        value: Raw CSV field value (e.g., "true", "false", "1", "0")

    Returns:
        True if value represents a truthy registration, else False.
    """
    if value is None:
        return False
    normalized = value.strip().lower()
    return normalized in {"true", "1", "yes", "y", "t"}


def split_by_registered(input_csv_path: Path) -> tuple[int, int]:
    """
    Split the input CSV into two CSVs by `registered` column value.

    Args:
        input_csv_path: Path to `check_progress.csv`.

    Returns:
        A tuple of (true_count, false_count) rows written.

    Raises:
        FileNotFoundError: If input file does not exist.
        ValueError: If `registered` column is missing.
    """
    if not input_csv_path.exists():
        raise FileNotFoundError(str(input_csv_path))

    out_true = input_csv_path.with_name("check_progress_registered_true.csv")
    out_false = input_csv_path.with_name("check_progress_registered_false.csv")

    true_count = 0
    false_count = 0

    with input_csv_path.open("r", encoding="utf-8", newline="") as f_in:
        reader = csv.DictReader(f_in)
        if not reader.fieldnames:
            raise ValueError("Input CSV has no header row.")
        if "registered" not in reader.fieldnames:
            raise ValueError("Input CSV is missing required `registered` column.")

        with out_true.open("w", encoding="utf-8", newline="") as f_true, out_false.open(
            "w", encoding="utf-8", newline=""
        ) as f_false:
            writer_true = csv.DictWriter(f_true, fieldnames=reader.fieldnames)
            writer_false = csv.DictWriter(f_false, fieldnames=reader.fieldnames)
            writer_true.writeheader()
            writer_false.writeheader()

            for row in reader:
                if _parse_registered(row.get("registered")):
                    writer_true.writerow(row)
                    true_count += 1
                else:
                    writer_false.writerow(row)
                    false_count += 1

    return true_count, false_count


def main() -> None:
    """
    Entry point for CLI usage.
    """
    input_csv_path = Path(__file__).parent / "check_progress.csv"
    true_count, false_count = split_by_registered(input_csv_path)
    print(f"Input:  {input_csv_path}")
    print(f"Output: {input_csv_path.with_name('check_progress_registered_true.csv')} ({true_count} rows)")
    print(f"Output: {input_csv_path.with_name('check_progress_registered_false.csv')} ({false_count} rows)")
    print(f"Total:  {true_count + false_count} rows")


if __name__ == "__main__":
    main()

