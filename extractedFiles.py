"""
RDS Table Extractor → JSON
Connects to AWS RDS (MySQL or PostgreSQL) and exports all tables to JSON.

Output options:
  - One JSON file per table  (e.g. users.json, orders.json)
  - Single combined JSON file with all tables

Requirements:
    pip install pandas pymysql psycopg2-binary sqlalchemy

Usage:
    1. Edit the CONFIG section below
    2. Run: python rds_extract_to_json.py
"""

import json
import os
import sys
from datetime import datetime, date, time
from decimal import Decimal
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import create_engine, inspect, text


# ─────────────────────────────────────────────
# CONFIG — Edit these values before running
# ─────────────────────────────────────────────
CONFIG = {
    # Database type: "mysql" or "postgresql"
    "db_type": "postgresql",

    # RDS connection details
    "host": "iffa-com-au.cz666c0okizb.ap-southeast-2.rds.amazonaws.com",
    "port": 5432,          
    "database": "postgres",
    "username": "postgres",
    "password": "Kumar-iffa",
    
    "ssl": True,

    # Output mode: "single" (one big JSON) or "split" (one file per table)
    "output_mode": "split",

    # Output paths
    "output_file": "rds_export.json",       # used when output_mode = "single"
    "output_folder": "rds_json_exports",    # used when output_mode = "split"

    # JSON structure per table: "records" or "columns"
    # "records" → [ {"id": 1, "name": "Alice"}, ... ]   ← easiest to read
    # "columns" → { "id": [1, 2], "name": ["Alice", "Bob"] }
    "json_orient": "records",

    # Extraction limits (set None for no limit)
    "max_rows_per_table": None,     # e.g. 10000 to cap large tables

    # Optional: only extract specific tables (leave [] for ALL tables)
    "include_tables": [],           # e.g. ["users", "orders"]
    "exclude_tables": [],           # e.g. ["audit_log", "migrations"]

    # Pretty-print JSON (True = readable, False = compact/smaller file)
    "pretty_print": True,
}
# ─────────────────────────────────────────────


def build_connection_string(cfg):
    """Build SQLAlchemy connection URL."""
    password = quote_plus(cfg["password"])
    if cfg["db_type"] == "mysql":
        return (
            f"mysql+pymysql://{cfg['username']}:{password}"
            f"@{cfg['host']}:{cfg['port']}/{cfg['database']}"
        )
    elif cfg["db_type"] == "postgresql":
        return (
            f"postgresql+psycopg2://{cfg['username']}:{password}"
            f"@{cfg['host']}:{cfg['port']}/{cfg['database']}"
        )
    else:
        raise ValueError(f"Unsupported db_type '{cfg['db_type']}'. Use 'mysql' or 'postgresql'.")


def get_tables(engine, cfg):
    """Get list of tables to extract, applying include/exclude filters."""
    inspector = inspect(engine)
    all_tables = inspector.get_table_names()

    tables = [t for t in all_tables if t in cfg["include_tables"]] \
        if cfg["include_tables"] else all_tables

    if cfg["exclude_tables"]:
        tables = [t for t in tables if t not in cfg["exclude_tables"]]

    return tables


def fetch_table(engine, table_name, db_type, max_rows):
    """Fetch all rows from a table as a DataFrame."""
    limit_clause = f"LIMIT {max_rows}" if max_rows else ""
    if db_type == "mysql":
        query = f"SELECT * FROM `{table_name}` {limit_clause}"
    else:
        query = f'SELECT * FROM "{table_name}" {limit_clause}'
    with engine.connect() as conn:
        return pd.read_sql(text(query), conn)


def json_serializer(obj):
    """Handle non-serializable Python types (dates, Decimals, bytes)."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, time):
        return str(obj)
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, bytes):
        return obj.decode("utf-8", errors="replace")
    raise TypeError(f"Type {type(obj)} not serializable")


def df_to_json_data(df, orient):
    """Convert DataFrame to a JSON-serializable Python object."""
    if orient == "records":
        return df.to_dict(orient="records")
    elif orient == "columns":
        return df.to_dict(orient="list")
    else:
        return df.to_dict(orient="records")


def write_json(data, path, pretty):
    """Write data to a JSON file."""
    indent = 2 if pretty else None
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, default=json_serializer, ensure_ascii=False)


def transform_to_mongo_schema(combined_rds_data):
    """
    Transforms the relational RDS data into NoSQL MongoDB documents based on the schema mapping.
    Maps snake_case keys to camelCase, merges relational tables like contents/submissions.

    Tranforation Strategy:
    1. Mapping the Reference Tables: For tables that are simple reference data , we will directly map them to MongoDB collections with camelCase field names. These include contenttypes, countries, languages, genres, crewroles, awardcategories

    2. Mapping of Users Table:Users: user_entity + user_entity_roles → users
    3. Mapping of contents to submissions/filmenquiries 
    """
    import re
    def snake_to_camel(name):
        return re.sub(r'_([a-z])', lambda m: m.group(1).upper(), name)
        
    mongo_db = {}
    
    # Map simple collections
    table_map = {
        "award_categories": "awardcategories",
        "content_types": "contenttypes",
        "countries": "countries",
        "crew_roles": "crewroles",
        "genres": "genres",
        "languages": "languages",
    }
    
    for rds_table, mongo_coll in table_map.items():
        if rds_table in combined_rds_data:
            mongo_db[mongo_coll] = []
            for row in combined_rds_data[rds_table].get("data", []):
                new_row = {"_id": row.get("id")} if "id" in row else {}
                for k, v in row.items():
                    if k == "id": continue
                    new_row[snake_to_camel(k)] = v
                mongo_db[mongo_coll].append(new_row)
                
    # Transform contents & submissions -> test.submissions
    if "contents" in combined_rds_data:
        mongo_db["submissions"] = []
        rds_submissions = {s.get("content_id"): s for s in combined_rds_data.get("submissions", {}).get("data", []) if "content_id" in s}
        rds_content_genres = {}
        if "content_genres" in combined_rds_data:
            for cg in combined_rds_data["content_genres"].get("data", []):
                rds_content_genres.setdefault(cg.get("content_id"), []).append(cg.get("genre_id"))
                
        for content in combined_rds_data["contents"].get("data", []):
            sub_id = content.get("id")
            s_data = rds_submissions.get(sub_id, {})
            # Merge fields
            merged = {**content, **s_data}
            doc = {"_id": sub_id}
            doc["genreIds"] = rds_content_genres.get(sub_id, [])
            
            for k, v in merged.items():
                if k in ["id", "content_id"]: continue
                d_key = snake_to_camel(k)
                if k == "content_type_id": d_key = "contentTypeId"
                elif k == "language_id": d_key = "languageId"
                elif k == "country_id": d_key = "countryId"
                doc[d_key] = v
            mongo_db["submissions"].append(doc)

    return mongo_db


def main():
    cfg = CONFIG
    print(f"\n🔌 Connecting to {cfg['db_type'].upper()} at {cfg['host']}...")

    try:
        connect_args = {"connect_timeout": 10}
        if cfg["db_type"] == "postgresql":
            connect_args["sslmode"] = "require"
        engine = create_engine(
            build_connection_string(cfg),
            connect_args=connect_args
        )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("Connection successful.")
    except Exception as e:
        print(f"Connection failed: {e}")
        sys.exit(1)

    tables = get_tables(engine, cfg)
    if not tables:
        print("No tables found. Check filters or database permissions.")
        sys.exit(0)

    print(f"\n📋 Found {len(tables)} table(s): {', '.join(tables)}\n")

    if cfg["output_mode"] == "split":
        os.makedirs(cfg["output_folder"], exist_ok=True)

    combined = {
        "_meta": {
            "database": cfg["database"],
            "extracted_at": datetime.now().isoformat(),
            "tables": [],
        }
    }

    for table in tables:
        print(f"  ⬇️  Extracting: {table}...", end=" ", flush=True)
        try:
            df = fetch_table(engine, table, cfg["db_type"], cfg["max_rows_per_table"])
            data = df_to_json_data(df, cfg["json_orient"])
            print(f"{len(df):,} rows × {len(df.columns)} cols")

            if cfg["output_mode"] == "split":
                # One JSON file per table
                out_path = os.path.join(cfg["output_folder"], f"{table}.json")
                write_json({"table": table, "row_count": len(df), "data": data}, out_path, cfg["pretty_print"])
            else:
                # Accumulate into single file
                combined[table] = {"row_count": len(df), "data": data}
                combined["_meta"]["tables"].append(table)

        except Exception as e:
            print(f"Error: {e}")
            if cfg["output_mode"] == "single":
                combined[table] = {"error": str(e)}

    # Write target Mongo format file
    print("\n🔄 Transforming data to MongoDB schema (mongo_table.json)...")
    mongo_schema = transform_to_mongo_schema(combined)
    write_json(mongo_schema, "mongo_table.json", cfg["pretty_print"])
    print("✅  Transformation complete! Saved target schema to mongo_table.json")

    # Write single combined file
    if cfg["output_mode"] == "single":
        write_json(combined, cfg["output_file"], cfg["pretty_print"])
        print(f"\nDone! All tables saved to: {cfg['output_file']}")
    else:
        print(f"\nDone! JSON files saved to: {cfg['output_folder']}/")      

    print(f"   Tables exported: {len(tables)}\n")


if __name__ == "__main__":
    main()