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
# ------------------
def print_first_n_items(dataset_name, split, n):
    # Load the dataset
    dataset = load_dataset(dataset_name, split=split)

    # Print the first N items
    for i, item in enumerate(dataset):
        if i >= n:
            break
        print(f"Item {i + 1}:")

        # Saving values to variables
        question_id = item['question_id']
        db_id = item['db_id']
        question = item['question']
        evidence = item['evidence']
        sql = item['sql']
        difficulty = item['difficulty']

        # Printing the saved values
        print(f"  question_id: {question_id}")
        print(f"  db_id: {db_id}")
        print(f"  question: {question}")
        print(f"  evidence: {evidence}")
        print(f"  sql: {sql}")
        print(f"  difficulty: {difficulty}")
        print("------------------")


def normalize_sql(sql):
    # Replace backticks with double quotes for compatibility
    return sql.replace('`', '"')


def parse_sql(query):
    try:
        normalized_query = normalize_sql(query)
        parsed = parse_one(normalized_query)

        # Extract tables
        tables = set()
        if isinstance(parsed, exp.Select):
            for table in parsed.find_all(exp.Table):
                tables.add(table.name)

        # Extract columns
        columns = set()
        for col in parsed.find_all(exp.Column):
            columns.add(col.name)

        return tables, columns
    except Exception as e:
        print(f"Error parsing SQL: {e}")
        return set(), set()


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


def parse_sqlite_create_tables_to_json(sql_text):
    # Pattern to match CREATE TABLE statements
    create_table_pattern = re.compile(
        r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\((.*?)\)\s*;',
        re.DOTALL | re.IGNORECASE
    )

    # Pattern to match column definitions, now handling quoted names and constraints
    column_pattern = re.compile(
        r'\s*(?:\"?([^\"\s]+)\"?)\s+(?:[\w\s\(\)\+\-]+)(?:,|\s*\))',
        re.IGNORECASE
    )

    result = {}

    # Find all CREATE TABLE statements
    for match in create_table_pattern.finditer(sql_text):
        table_name = match.group(1)
        columns_block = match.group(2)

        # Extract column names from the table definition
        columns = column_pattern.findall(columns_block)
        # Remove empty matches which can occur due to constraints or foreign key definitions
        columns = [col for col in columns if col]

        # Store the result
        result[table_name] = columns

    # Convert to JSON
    return json.dumps(result, indent=4)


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


def schema_to_set(schema_dict):
    # return {f"{table}.{column}" for table in schema_dict for column in schema_dict[table]}
    return {f"{table.lower()}.{column.lower()}" for table in schema_dict for column in schema_dict[table]}


def schema_to_list(schema_dict):
    # return [f"{table}.{column}" for table in schema_dict for column in schema_dict[table]]
    return [f"{table.lower()}.{column.lower()}" for table in schema_dict for column in schema_dict[table]]


def calculate_recall_fpr(retrieved_items, gold_items):
    # Convert all table names to lowercase
    # retrieved_set = set(retrieved_tables)
    # gold_set = set(gold_tables)
    # print("--slr-fpr-calculation- before: \n")
    # print("ret_set: ", retrieved_items)
    # print("gold_set: ", gold_items)
    # print("--- === ---")
    if isinstance(retrieved_items, list) and isinstance(gold_items, list):
        retrieved_set = set(item.lower() for item in retrieved_items)
        gold_set = set(item.lower() for item in gold_items)
    else:
        retrieved_set = retrieved_items
        gold_set = gold_items
    # print("--slr-fpr-calculation-after: \n")
    # print("ret_set: ", retrieved_set)
    # print("gold_set: ", gold_set)
    # print("--- === ---")
    # True Positives: Correctly retrieved tables
    true_positives = retrieved_set.intersection(gold_set)

    # False Positives: Tables retrieved but not in gold tables
    false_positives = retrieved_set - gold_set

    # Recall calculation: TP / (TP + FN) = TP / Gold
    recall = len(true_positives) / len(gold_set) if len(gold_set) > 0 else 0.0

    # False Positive Rate calculation: FP / Retrieved
    fpr = len(false_positives) / len(retrieved_set) if len(retrieved_set) > 0 else 0.0

    return recall, fpr


# ------ ------------ ------------- --------

def parse_tables_and_columns_from_llm_response(json_data):
    # Assuming json_data is a string representation of the JSON or already parsed into a dictionary
    if isinstance(json_data, str):
        try:
            data = json.loads(json_data)
        except json.JSONDecodeError:
            print("Invalid JSON string provided.")
            return None, None, None
    else:
        data = json_data  # If it's already a dict, we use it as is

    # Extracting table names and columns, excluding 'cot'
    result = {}
    all_tables = []
    all_columns = []
    for table_name, columns in data.items():
        if table_name.lower() != 'chain of thought reasoning':  # Check if the table name is not 'cot' (case-insensitive)
            # Convert table name to title case for consistency if needed
            normalized_table_name = table_name.title()
            result[normalized_table_name] = columns
            all_tables.append(normalized_table_name)
            all_columns.extend(columns)

    return result, all_tables, list(set(all_columns))  # Remove duplicates by converting to a set then back to list


def parse_tables_and_columns_schema(json_data):
    # Assuming json_data is a string representation of the JSON or already parsed into a dictionary
    if isinstance(json_data, str):
        try:
            data = json.loads(json_data)
        except json.JSONDecodeError:
            print("Invalid JSON string provided.")
            return None, None
    else:
        data = json_data  # If it's already a dict, we use it as is

    # Extracting table names and columns, excluding 'cot'
    result = {}
    all_tables = []
    all_columns = []
    for table_name, columns in data.items():
        normalized_table_name = table_name.title()
        result[normalized_table_name] = columns
        all_tables.append(normalized_table_name)
        all_columns.extend(columns)

    return all_tables, list(set(all_columns))


# ---------- --------------- -------------------- ------------- --------------- ----------

def sql_gen_prompt(schema, evidence, question):
    prompt = f"""
You are a data science expert.
Below, you are presented with a database schema and a question.
Your task is to read the schema, understand the question, and generate a valid
SQLite query to answer the original question.
Before generating the final SQL query think step by step on how to write the
query.

Database Schema:

{schema}

This schema offers an in-depth description of the database’s architecture,
detailing tables, columns, primary keys, foreign keys, and any pertinent
information regarding relationships or constraints. Special attention should
be given to the examples listed beside each column (if any), as they directly hint at
which columns are relevant to our query.

Database admin instructions:
- Make sure you only output the information that is asked in the question. If
the question asks for a specific column, make sure to only include that column
in the SELECT clause, nothing more.
- Predicted query should return all of the information asked in the question
without any missing or extra information.

Question Information:
{question}

Hint: 
{evidence}

The question information such as subquestions and keywords and hint aim to direct your focus towards the specific elements of the
database schema that are crucial for answering the question effectively.

Please respond with a JSON object structured as follows:
{{
"chain_of_thought_reasoning": "Your thought process on how you arrived at the
final SQL query.",
"SQL": "Your SQL query in a single string."
}}

Priority should be given to columns that have been explicitly matched with
examples relevant to the question’s context.

Take a deep breath and think step by step to find the correct SQLite SQL
query for the original question.
    """

    return prompt

def sql_gen_prompt_openrouter(schema, evidence, question):
    prompt = f"""
You are a data science expert.
Below, you are presented with a database schema and a question.
Your task is to read the schema, understand the question, and generate a valid
SQLite query to answer the original question.
Before generating the final SQL query think step by step on how to write the
query.

Database Schema:

{schema}

This schema offers an in-depth description of the database’s architecture,
detailing tables, columns, primary keys, foreign keys, and any pertinent
information regarding relationships or constraints. Special attention should
be given to the examples listed beside each column (if any), as they directly hint at
which columns are relevant to our query.

Database admin instructions:
- Make sure you only output the information that is asked in the question. If
the question asks for a specific column, make sure to only include that column
in the SELECT clause, nothing more.
- Predicted query should return all of the information asked in the question
without any missing or extra information.

Question Information:
{question}

Hint: 
{evidence}

The question information such as subquestions and keywords and hint aim to direct your focus towards the specific elements of the
database schema that are crucial for answering the question effectively.

Please respond with a JSON object structured as follows:
{{
"SQL": "Your SQL query in a single string."
}}

Priority should be given to columns that have been explicitly matched with
examples relevant to the question’s context.

Take a deep breath and think step by step to find the correct SQLite SQL
query for the original question.
    """

    return prompt


# ---------- ------------- ------------ ----

def merge_table_dicts(dict1, dict2):
    # Create a new dictionary to store the merged result
    merged_dict = {}

    # Add all tables from dict1
    for table, columns in dict1.items():
        merged_dict[table] = list(set(columns))  # Convert to set to remove duplicates, back to list

    # Process dict2
    for table, columns in dict2.items():
        if table in merged_dict:
            # If table exists in both, perform union of columns
            merged_dict[table] = list(set(merged_dict[table]).union(set(columns)))
        else:
            # If table is unique to dict2, add it directly
            merged_dict[table] = list(set(columns))

    return merged_dict


def append_to_json_file(file_path, question_id, value):
    # Check if the file exists
    if not os.path.exists(file_path):
        # If not, create an empty dictionary in the new JSON file
        with open(file_path, 'w') as json_file:
            json.dump({}, json_file)
        print(f"Created new JSON file at {file_path}")

    data = {}
    # Read the existing JSON file
    with open(file_path, 'r') as json_file:
        data = json.load(json_file)

    # Append the new data
    data[question_id] = value

    # Write the updated data back to the JSON file
    with open(file_path, 'w') as json_file:
        json.dump(data, json_file, indent=4)

    print(f"Appended entry with question_id {question_id} to {file_path}")

# ------- --------------- ------------- ----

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


# --------- -------- ---------------
def nice_look_table(column_names: list, values: list):
    rows = []
    # Determine the maximum width of each column
    widths = [max(len(str(value[i])) for value in values + [column_names]) for i in range(len(column_names))]

    # Print the column names
    header = ''.join(f'{column.rjust(width)} ' for column, width in zip(column_names, widths))
    # print(header)
    # Print the values
    for value in values:
        row = ''.join(f'{str(v).rjust(width)} ' for v, width in zip(value, widths))
        rows.append(row)
    rows = "\n".join(rows)
    final_output = header + '\n' + rows
    return final_output


def generate_schema_prompt(db_path, num_rows=4):
    # extract create ddls
    '''
    :param root_place:
    :param db_name:
    :return:
    '''

    # print("generate schema prompt.------> ")
    full_schema_prompt_list = []
    conn = sqlite3.connect(db_path)
    # Create a cursor object
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()

    # print('tables: ', tables)

    schemas = {}
    for table in tables:
        if table == 'sqlite_sequence':
            continue
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='{}';".format(table[0]))
        create_prompt = cursor.fetchone()[0]
        schemas[table[0]] = create_prompt

        if num_rows:
            cur_table = table[0]
            if cur_table in ['order', 'by', 'group']:
                cur_table = "`{}`".format(cur_table)

            # cursor.execute("SELECT * FROM {} LIMIT {}".format(cur_table, num_rows))

            cursor.execute("SELECT * FROM {}".format(cur_table))
            column_names = [description[0] for description in cursor.description]
            values = cursor.fetchall()

            df = pd.DataFrame(values, columns=column_names)
            # print(df.head())
            # df_markdown = df.to_markdown(index=False)
            # print(df_markdown)
            # --------- ----------- -------- --------

            result = {}

            # Iterate through each column
            for column in df.columns:
                # Create key in format 'dataframe_name.column_name'
                key = f"{cur_table}.{column}"
                # Get 3 distinct values, or all if less than 3
                distinct_values = df[column].dropna().unique()[:num_rows].tolist()
                result[key] = distinct_values

            column_values = json.dumps(result, indent=4)
            verbose_prompt = "/* \n {} distinct sample coulumn values of the table {}:\n {} \n */".format(num_rows,
                                                                                                          cur_table,
                                                                                                          column_values)
            # ----- -------- --------- -------- --------

            # rows_prompt = nice_look_table(column_names=column_names, values=values)
            # verbose_prompt = "/* \n {} example rows: \n SELECT * FROM {} LIMIT {}; \n {} \n */".format(num_rows,
            #                                                                                            cur_table,
            #                                                                                            num_rows,
            #                                                                                            rows_prompt)
            # verbose_prompt = "/* \n {} example rows: \n SELECT * FROM {} LIMIT {}; \n {} \n */".format(num_rows,
            #                                                                                            cur_table,
            #                                                                                            num_rows,
            #                                                                                            df_markdown)
            schemas[table[0]] = "{} \n {}".format(create_prompt, verbose_prompt)

    for k, v in schemas.items():
        full_schema_prompt_list.append(v)

    schema_prompt = "\n\n".join(full_schema_prompt_list)

    return schema_prompt


# ------------- ------------ --------
def append_to_filename(base_path, suffix):
    base, ext = os.path.splitext(base_path)
    new_filename = f"{base}{suffix}{ext}"
    return new_filename



if __name__ == "__main__":
    # Example usage
    dataset_name = "micpst/bird"  # The dataset to load

    split = "dev"  # Assuming 'train' split exists; adjust if necessary
    # dataset_name = "xu3kev/BIRD-SQL-data-train"
    # split = "train"
    # n = 10  # Number of items to print
    # 15-65

    start = 1020
    end = 1250
    instance_ids = list(range(start, end))
    # print_first_n_items(dataset_name, split, n)

    dataset = load_dataset(dataset_name, split=split)

    number_of_samples = 0

    # ------------------------------------------------- -------------------- ----------------- -----------------------

    dev_gold_schema_path = "dev_gold_schema_lst.json"
    with open(dev_gold_schema_path, 'r') as file:
        dev_gold_schema = json.load(file)

    # model_family = "gpt"
    # model_family = "gemini"
    model_family = "openrouter"
    print("Model Family: ", model_family)

    llm = "qwen"  # LLMs = ["gemini", "gpt_4o_mini", "deepseek", "qwen"]

    # ------------------------------------------------- -------------------- ----------------- -----------------------
    # schema_links_path = "bird_output/bidirectional_sl_Apr19_A_0_1533_gpt_4o_mini.csv"
    # schema_links_path = "bird_output/bidirectional_sl_Apr22_A_0-1533_gemini.csv"
    schema_links_path = "bird_output/bidirectional_sl_Apr22_A_0-1533_deepseek.csv"
    # schema_links_path = "bird_output/bidirectional_sl_Apr22_A_0-1533_qwen.csv"


    schema_links = pd.read_csv(schema_links_path)

    base_sql_output_file_path = 'bird_output/bird_sql_run_sql_gen.json'
    # ------------------------------------------------- -------------------- ----------------- -----------------------

    for i, item in enumerate(dataset):
        if i in instance_ids:

            print(f"Item {i + 1}:")
            question_id = item['question_id']
            db_id = item['db_id']
            question = item['question']
            evidence = item['evidence']
            # sql = item['SQL']
            sql = item['sql']
            # schema = item['schema']
            difficulty = item['difficulty']
            print(f"  question_id: {question_id}")
            print(f"  db_id: {db_id}")
            print(f"  question: {question}")
            # print(f"  evidence: {evidence}")
            # print(f"  sql: {sql}")
            print(f"  difficulty: {difficulty}")

            # ----------------------- -------------- ---------------- ---------------------- ------------ ----
            # ----------- ---------- -------- Gold Schema --------------------------------

            print(" ------- -----------> Read the values from the schema links file <------------------- -----------\n")
            # print(schema_links['question_id'], type(schema_links['question_id']), type(question_id))
            try:

                row = schema_links.iloc[i]

                if not row.empty:
                    question_aug = row['question']
                    bidirectional_schema = row['bidirectional_schema']
                    gold_schema = row['gold_schema']

                    print(f"Question ID: {question_id}")
                    print(f"Question Augmentation: {question_aug}")
                    print(f"Bidirectional Schema: {bidirectional_schema}\n")
                    print(f"GOld Schema: {bidirectional_schema}\n")
                else:
                    print(f"Question ID {question_id} not found in the CSV.\n")
            except:
                print("error schema linking file")
                continue

            # -------------------------------------------------------------------------------------
             # 1036,'x','x','x','x','x','x','x','x','x','x','x','x','x','x','x',

            if question_aug == "'x'":
                print("empty schema linking. ")
                # bidirectional_schema = full_schema
                # gold_schema = full_schema
                continue

            print("------ ----------- -----> SQL Generation <------------- ------------ -----------")
            # ------------- ---------------- SQL Generation Full Schema -----------------------
            print("-------- ----------------> Full Schema - SQL <-------- ------------ ------------\n")

            full_schema_json_file = "full_schema_bird.json"
            with open(full_schema_json_file, 'r') as f:
                data = json.load(f)

            try:
                print("db_id_for--> get full schema: ", db_id)
                full_schema = data.get(db_id)
                print(f"Full Schema: {full_schema}\n")
            except:
                print("full schema read error!")
                continue
            # ------------------------------------------------- -------------------- ----------------- -----------------------
            # prompt = sql_gen_prompt(full_schema, evidence, question_aug)
            prompt = sql_gen_prompt_openrouter(full_schema, evidence, question_aug)
            # print("Full Schema SQL Prompt: \n", prompt, "\n----------\n\n")

            try:
                # sql_response = get_completion(prompt, temparature=0.2)
                sql_response = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)
                # print("sql_response: ", sql_response)
                # sql_response = sql_response.strip('```json\n').strip('```').strip()

                # --- for qwen ------

                start_marker = "```json\n"
                end_marker = "```"
                start_index = sql_response.find(start_marker) + len(start_marker)
                end_index = sql_response.find(end_marker, start_index)
                sql_response = sql_response[start_index:end_index].strip()

                print("sql_response: ", sql_response)
                json_object = json.loads(sql_response)

                gen_sql_query = json_object['SQL']
                # print("SQL-retrieved schema: \n", sql_response)
                print("\nSQL-Full:\n", gen_sql_query)
            except:
                print("sql parsing error.\n\n")
                gen_sql_query = ""

            # ----------------- -------------- --------------- --------------
            suffix = "_Apr28_B_"+llm+"_full"
            file_path = append_to_filename(base_sql_output_file_path, suffix)

            value = gen_sql_query + '\t----- bird -----\t' + db_id
            append_to_json_file(file_path, question_id, value)

            print("------------------")

            # --------------- -----Ret Schema ---- ------
            print("-------- ----------------> Retrieved Schema - SQL <-------- ------------ ------------ \n")
            # print(type(question_aug), type(bidirectional_schema))
            # print("question before sql gen: ", question_aug, "\nschema: \n", bidirectional_schema)

            # prompt = sql_gen_prompt(bidirectional_schema, evidence, question_aug)
            prompt = sql_gen_prompt_openrouter(bidirectional_schema, evidence, question_aug)
            # print("Retrieved Schema Prompt: \n", prompt, "\n----------\n\n")
            try:
                # sql_response = get_completion(prompt, temparature=0.2)
                sql_response = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)
                # print("sql_response: ", sql_response)
                # sql_response = sql_response.strip('```json\n').strip('```').strip()
                # --- for qwen ------

                start_marker = "```json\n"
                end_marker = "```"
                start_index = sql_response.find(start_marker) + len(start_marker)
                end_index = sql_response.find(end_marker, start_index)
                sql_response = sql_response[start_index:end_index].strip()

                print("sql_response: ", sql_response)
                json_object = json.loads(sql_response)

                gen_sql_query = json_object['SQL']
                # print("SQL-retrieved schema: \n", sql_response)
                print("\nSQL-Ret:\n", gen_sql_query)
            except:
                print("sql parsing error.\n\n")
                gen_sql_query = ""

            # ----------------- -------------- --------------- --------------
            suffix = "_Apr28_B_" + llm + "_ret"
            file_path = append_to_filename(base_sql_output_file_path, suffix)

            value = gen_sql_query + '\t----- bird -----\t' + db_id
            append_to_json_file(file_path, question_id, value)

            print("------------------")

            # # ------ ------- ---Gold Schema-------- ------- -------

            print("-------- ----------------> Gold Schema - SQL <-------- ------------ ------------ \n")
            # prompt = sql_gen_prompt(bidirectional_schema, evidence, question_aug)
            prompt = sql_gen_prompt_openrouter(gold_schema, evidence, question_aug)
            # print("Gold Schema SQL Prompt: \n", prompt, "\n----------\n\n")
            try:
                # sql_response = get_completion(prompt, temparature=0.2)
                sql_response = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)
                # print("sql_response: ", sql_response)
                # sql_response = sql_response.strip('```json\n').strip('```').strip()



                # --- for qwen ------
                start_marker = "```json\n"
                end_marker = "```"
                start_index = sql_response.find(start_marker) + len(start_marker)
                end_index = sql_response.find(end_marker, start_index)
                sql_response = sql_response[start_index:end_index].strip()

                print("sql_response: ", sql_response)
                json_object = json.loads(sql_response)

                gen_sql_query= json_object['SQL']
                # print("SQL-retrieved schema: \n", sql_response)
                print("\nSQL-Gold:\n", gen_sql_query)
            except:
                print("sql parsing error.\n\n")
                gen_sql_query = ""

            # ----------------- -------------- --------------- --------------
            suffix = "_Apr28_B_" + llm + "_gold"
            file_path = append_to_filename(base_sql_output_file_path, suffix)

            value = gen_sql_query + '\t----- bird -----\t' + db_id
            append_to_json_file(file_path, question_id, value)

            print("------------------")

        # ------------ -------- --------- -------- ------- ------------- ------


            # question_id = "0"
            # value = "SELECT MAX(`Percent (%) Eligible Free (K-12)`) FROM frpm WHERE `County Name` = 'Alameda';\t----- bird -----\tcalifornia_schools"
