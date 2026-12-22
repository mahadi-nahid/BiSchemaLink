from datasets import load_dataset
from sqlglot import parse_one, exp
from utils.llm_agents import *
import pandas as pd
import re
import os
import json
import warnings
import csv
from sqlglot import parse_one, expressions as exp
import sqlite3
from typing import Dict, List, Tuple

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
warnings.filterwarnings("ignore")
# warnings.filterwarnings("ignore")

# ----------------------- -------------- ---------------- ---------------------- ------------ ---------------------

def get_db_schema(path):
    with sqlite3.connect(path, uri=True) as conn:
        # conn.text_factory = bytes
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()
        schemas = {}
        for table in tables:
            cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='{}';".format(table[0]))
            schemas[table[0]] = cursor.fetchone()[0]

    return schemas


def extract_schema(sqlite_file):
    conn = sqlite3.connect(sqlite_file)
    cursor = conn.cursor()

    # Get all table names
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()

    schema = {}

    for table_name in tables:

        table = table_name[0]
        if table == 'sqlite_sequence':
            continue
        cursor.execute(f"PRAGMA table_info({table});")
        columns_info = cursor.fetchall()
        # Each column_info is (cid, name, type, notnull, dflt_value, pk)
        columns = [col[1] for col in columns_info]
        schema[table] = columns

    conn.close()
    return schema

def pasre_ddl_prompt(ddl):
    prompt = f"""
        Please parse the following SQL DDL to extract table names and their column names. 
        Do not include ```json in your response. Return the result in JSON format like this:
        {{
            "table1": ["col1", "col2", "col3", ...],
            "table2": ["col1", "col2", ...],
            ...
        }}

        SQL DDL:

        {ddl}

        """

    return prompt


def append_to_json_object(file_path, new_data):
    """
    file_path: path to a JSON file whose top-level is a dict.
    new_data: a dict of key/value pairs to add or overwrite.
    """
    # 1) Load existing data (or start empty)
    if os.path.exists(file_path):
        with open(file_path, 'r') as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                data = {}
    else:
        data = {}

    # 2) Update in-memory object
    data.update(new_data)

    # 3) Write back (pretty-printed)
    with open(file_path, 'w') as f:
        json.dump(data, f, indent=4)
    print(f"Schema saved to {file_path}")


import json


def read_schema_from_json(json_file, database_name):
    with open(json_file, 'r') as f:
        data = json.load(f)

    # Get the schema for the specified database
    schema = data.get(database_name)

    if schema is None:
        print(f"No schema found for database: {database_name}")
    else:
        print(f"Schema for '{database_name}':")
        for table, columns in schema.items():
            print(f"  Table: {table}")
            for col in columns:
                print(f"    - {col}")

    return schema


if __name__ == "__main__":

    DATABASES = ['california_schools', 'card_games', 'codebase_community', 'debit_card_specializing',
                 'european_football_2', 'formula_1', 'student_club', 'superhero',
                 'thrombosis_prediction', 'toxicology', 'financial']

    # DATABASES = ['financial']

    model_family = "gemini"

    for db_id in DATABASES:

        db_path = f"../BIRD/bird_dev/{db_id}/{db_id}.sqlite"

        print("DB: ", db_id)

        schema = get_db_schema(db_path)
        print(schema)
        print("------" * 10)
        try:
            schema = extract_schema(db_path)
        except:
            print("error...!")

            prompt = pasre_ddl_prompt(schema)
            # schema_dict = get_completion(prompt, temperature=0)
            schema = call_llm(prompt=prompt, temparature=0, model_type=model_family)

            print("Schema Response: ", schema)
            schema = schema.strip('```json\n').strip('```').strip()
            try:
                schema = json.loads(schema)
                # print("schema_dict = ", schema_dict, "\n type(schema_dict) = ", type(schema_dict))
            except:
                print("parse ddl error. ")
                continue

        print("Schema:\n", schema)

        full_schema = {db_id: schema}

        # full_schema_json_file = "full_schema_bird.json"
        full_schema_json_file = "full_schema_bird_1.json"
        append_to_json_object(full_schema_json_file, full_schema)


        schema = read_schema_from_json(full_schema_json_file, db_id)
        print("schema: \n", schema)
        print("------"*10)
        # Print nicely
        # for table, columns in schema.items():
        #     print(f"Table: {table}")
        #     for col in columns:
        #         print(f"  - {col}")

