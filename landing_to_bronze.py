"""
Converts the SplitStats CSV exports into Delta Lake tables.

Each CSV becomes its own Delta table (a folder containing Parquet data files
+ a _delta_log/ transaction log). Re-running this script appends a new
version to each table's history rather than duplicating rows blindly --
here we use mode="overwrite" since these are full re-exports each time,
but you could switch to "append" if you're only ever adding new rows.
"""

import pandas as pd
from deltalake import write_deltalake

SOURCE_DIR = "data/landing"
DELTA_DIR = "data/bronze"

TABLES = {
    "competitions": "SplitStats_Competitions.csv",
    "lineups": "SplitStats_Lineups.csv",
    "stats": "SplitStats_Stats.csv",
}

DATE_COLUMNS = {
    "competitions": ["Start date", "End date"],
}


def convert():
    for table_name, csv_file in TABLES.items():
        csv_path = f"{SOURCE_DIR}/{csv_file}"
        df = pd.read_csv(csv_path)

        for col in DATE_COLUMNS.get(table_name, []):
            if col in df.columns:
                df[col] = pd.to_datetime(df[col])

        delta_path = f"{DELTA_DIR}/{table_name}"
        write_deltalake(delta_path, df, mode="overwrite")
        print(f"Wrote {len(df)} rows -> {delta_path}")


if __name__ == "__main__":
    convert()
