import json
# import sqlglot
import sqlite3
import os
from sqlglot import parse_one, expressions as exp

def parse_sql_tables_columns_sqlglot(sql_query):
    """
    Parse table names and their column names from a SQL query using SQLGlot.
    Returns a dictionary with table names as keys and lists of column names as values.
    """
    try:
        # Parse the SQL query into an AST
        parsed = parse_one(sql_query.lower())

        # Initialize result dictionary
        table_columns = {}

        # Extract tables
        tables = {}
        for table in parsed.find_all(exp.Table):
            table_name = table.name
            alias = table.alias or table_name
            tables[alias] = table_name
            if table_name not in table_columns:
                table_columns[table_name] = []

        # Extract columns and map them to tables
        for column in parsed.find_all(exp.Column):
            col_name = column.name
            table_ref = column.table

            if table_ref:
                # If column has a table reference (e.g., users.id)
                actual_table = tables.get(table_ref, table_ref)
                if actual_table in table_columns and col_name not in table_columns[actual_table]:
                    table_columns[actual_table].append(col_name)
            else:
                # If no table reference, add to all tables (context-dependent)
                for table_name in table_columns:
                    if col_name not in table_columns[table_name] and col_name != '*':
                        table_columns[table_name].append(col_name)

        # Remove tables with no columns (optional, depends on your needs)
        table_columns = {k: v for k, v in table_columns.items() if v}

        return table_columns

    except Exception as e:
        print(f"Error parsing SQL query: {e}")
        return {}



def extract_tables_and_columns_grouped(sql_query, db_schema):
    try:
        parsed = sqlglot.parse_one(sql_query)
    except Exception as e:
        print(f"Failed to parse SQL: {sql_query}\nError: {e}")
        return {}

    # Find table aliases and actual table names
    table_objects = list(parsed.find_all(sqlglot.exp.Table))
    table_alias_map = {t.alias_or_name: t.name for t in table_objects if t.name}

    # Initialize mapping: table → set of columns (from schema)
    table_columns = {table_name: set() for table_name in db_schema.keys()}

    # Find columns and map to actual tables
    for col in parsed.find_all(sqlglot.exp.Column):
        table_ref = col.table
        col_name = col.name

        if table_ref and table_ref in table_alias_map:
            actual_table = table_alias_map[table_ref]
        else:
            # If no table prefix, search which table has the column
            actual_table = next((tbl for tbl, cols in db_schema.items() if col_name in cols), None)

        if actual_table:
            table_columns.setdefault(actual_table, set()).add(col_name)

    # Clean up: keep only tables with non-empty columns, convert sets to sorted lists
    table_columns = {table: sorted(list(cols)) for table, cols in table_columns.items() if cols}

    return table_columns

def read_database_schema(sqlite_path):
    conn = sqlite3.connect(sqlite_path)
    cursor = conn.cursor()

    schema = {}

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()

    for (table_name,) in tables:
        cursor.execute(f"PRAGMA table_info('{table_name}');")
        columns_info = cursor.fetchall()
        columns = [col[1] for col in columns_info]
        schema[table_name] = columns

    conn.close()
    return schema

def process_spider_dev_file(input_file, database_folder, output_file):
    with open(input_file, 'r') as f:
        data = json.load(f)

    output_data = {}

    for item in data:
        question = str(item.get('question'))
        sql_query = item.get('query')
        db_id = item.get('db_id')

        if not sql_query or not db_id:
            continue

        db_path = os.path.join(database_folder, db_id, f"{db_id}.sqlite")
        if not os.path.exists(db_path):
            print(f"Database file not found for {db_id}")
            continue

        db_schema = read_database_schema(db_path)
        if db_id == 'concert_singer':
            print("db_id", db_id, "\ndb_schema:", db_schema)
        # extracted = extract_tables_and_columns_grouped(sql_query, db_schema)
        extracted = parse_sql_tables_columns_sqlglot(sql_query)
        output_data[question] = extracted

    with open(output_file, 'w') as f_out:
        json.dump(output_data, f_out, indent=2)

    print(f"Extraction completed! Results saved to {output_file}")

# Example usage
input_json_file = 'spider/dev.json'  # Spider dev set
database_folder = 'spider/database'  # Spider databases folder
output_json_file = 'spider-outputs/gold_schema-2.json'

process_spider_dev_file(input_json_file, database_folder, output_json_file)
