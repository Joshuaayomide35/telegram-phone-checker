"""
Convert check_progress.json to CSV format.

This script reads the JSON file and converts the results array into a CSV file,
handling all fields including optional ones.
"""

import json
import csv
from pathlib import Path


def convert_json_to_csv(json_file_path: str, csv_file_path: str) -> None:
    """
    Convert JSON file to CSV format.
    
    Args:
        json_file_path: Path to the input JSON file
        csv_file_path: Path to the output CSV file
    """
    # Read JSON file
    print(f"Reading JSON file: {json_file_path}")
    with open(json_file_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Extract results array
    results = data.get('results', [])
    print(f"Found {len(results)} records")
    
    # Collect all unique field names from all records
    fieldnames = set()
    for record in results:
        fieldnames.update(record.keys())
    
    # Convert to sorted list for consistent column order
    fieldnames = sorted(list(fieldnames))
    
    # Write to CSV
    print(f"Writing CSV file: {csv_file_path}")
    with open(csv_file_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        
        for record in results:
            # Convert None/null values to empty string for CSV
            csv_record = {}
            for field in fieldnames:
                value = record.get(field)
                if value is None:
                    csv_record[field] = ''
                elif isinstance(value, bool):
                    csv_record[field] = str(value).lower()
                else:
                    csv_record[field] = str(value)
            writer.writerow(csv_record)
    
    print(f"Conversion complete! CSV file saved to: {csv_file_path}")
    print(f"Total records: {len(results)}")
    print(f"Columns: {', '.join(fieldnames)}")


if __name__ == '__main__':
    json_path = Path(__file__).parent / 'check_progress.json'
    csv_path = Path(__file__).parent / 'check_progress.csv'
    
    convert_json_to_csv(str(json_path), str(csv_path))
