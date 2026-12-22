import sqlite3
import os
import json

def read_schema_and_samples(sqlite_path, n_samples=3):
    conn = sqlite3.connect(sqlite_path)
    cursor = conn.cursor()

    schema = {}
    samples = {}

    # Get all tables
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()

    for (table_name,) in tables:
        # Get columns
        cursor.execute(f"PRAGMA table_info('{table_name}');")
        columns_info = cursor.fetchall()
        columns = [col[1] for col in columns_info]  # col[1] is the column name
        schema[table_name] = columns

        # Get distinct sample values for each column
        table_samples = {}
        for col in columns:
            try:
                cursor.execute(f"SELECT DISTINCT {col} FROM {table_name} LIMIT {n_samples};")
                values = [row[0] for row in cursor.fetchall()]
                table_samples[col] = values
            except Exception as e:
                print(f"Failed to fetch samples for {table_name}.{col}: {e}")
                table_samples[col] = []

        samples[table_name] = table_samples

    conn.close()
    return schema, samples

def process_all_databases(database_folder, output_schema_file, output_samples_file=None, n_samples=3):
    all_schemas = {}
    all_samples = {}

    db_folders = [d for d in os.listdir(database_folder) if os.path.isdir(os.path.join(database_folder, d))]
    print(f"Found databases: {db_folders}")

    for db_id in db_folders:
        sqlite_path = os.path.join(database_folder, db_id, f"{db_id}.sqlite")
        if not os.path.exists(sqlite_path):
            print(f"Skipping {db_id} (no sqlite file found)")
            continue

        print(f"Processing database: {db_id}")
        schema, samples = read_schema_and_samples(sqlite_path, n_samples)
        all_schemas[db_id] = schema

        if output_samples_file:
            all_samples[db_id] = samples

    # Write schemas to JSON
    with open(output_schema_file, 'w') as f:
        json.dump(all_schemas, f, indent=2)
    print(f"Saved all database schemas to {output_schema_file}")

    # Optionally write samples to JSON
    if output_samples_file:
        with open(output_samples_file, 'w') as f:
            json.dump(all_samples, f, indent=2)
        print(f"Saved all sample values to {output_samples_file}")

# Example usage
database_folder = 'spider/database'  # Root Spider database folder
output_schema_json = 'spider-outputs/all_db_schemas.json'
output_samples_json = 'spider-outputs/all_db_samples.json'

process_all_databases(database_folder, output_schema_json, output_samples_json, n_samples=3)
