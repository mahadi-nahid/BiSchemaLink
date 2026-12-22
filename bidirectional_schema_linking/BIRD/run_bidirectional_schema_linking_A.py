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

# ----------------------- -------------- ---------------- ---------------------- ------------ ---------------------

# ----------------------- -------------- ---------------- ---------------------- ------------ ---------------------

# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------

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

# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------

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

# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------

def select_relevant_columns_prompt_2(schema, evidence, question):
    prompt = """
    You are tasked with identifying the relevant columns from a database schema needed to write an SQL query form a natural language question. The schema is provided as a dictionary where keys are table names and values are lists of column names (e.g., {"Employees": ["ID", "Name"]}). You will receive:
- The original question.
- A list of subquestions breaking down the original question into simpler parts.
- A list of keywords extracted from the question.
- The schema containing tables and their full column lists.
- An optional hint (if provided).

Your goal is to select the columns from each table required to construct an SQL query that answers the question. To ensure high recall, include any column that might be relevant based on the original question, subquestions, or keywords, such as columns for filtering, joining, or computing results. 
Output the result as a JSON-formatted dictionary where keys are the table names from the filtered schema and values are the selected column names, like {"table1": ["col1"], "table2": ["col2"]}.

Here are some examples:

Example 1:
Filtered Schema: {"Employees": ["ID", "Name", "Salary", "DepartmentID"]}
Original Question: "What are the names of employees?"
Subquestions: ["Which employees exist?", "What are their names?"]
Keywords: ["names", "employees"]
Output: {"Employees": ["Name"]}

Example 2:
Filtered Schema: {"Employees": ["ID", "Name", "Salary", "DepartmentID"], "Departments": ["ID", "Name", "Location"]}
Original Question: "What is the average salary of employees in the sales department?"
Subquestions: ["Which employees are in the sales department?", "What are the salaries of those employees?", "What is the average of those salaries?"]
Keywords: ["average", "salary", "employees", "sales", "department"]
Output: {"Employees": ["Salary", "DepartmentID"], "Departments": ["ID", "Name"]}

Example 3:
Filtered Schema: {"Orders": ["ID", "CustomerID", "Amount", "Date"], "Customers": ["ID", "Name", "City"]}
Original Question: "What is the total order amount for customers in Boston?"
Subquestions: ["Which customers are in Boston?", "Which orders belong to those customers?", "What is the total amount of those orders?"]
Keywords: ["total", "order", "amount", "customers", "Boston"]
Output: {"Orders": ["CustomerID", "Amount"], "Customers": ["ID", "City"]}

Now, identify the relevant columns for the following:


    """

    prompt += f"""
        Schema: {schema}
        
    Question Information: {question}

    Hint: {evidence}

    Please respond with a JSON object structured as follows:
{{
"chain of thought reasoning": "Your reasoning for selecting the columns, be
concise and clear.",
"table name1": ["column1", "column2", ...],
"table name2": ["column1", "column2", ...],
...
}}
Make sure your response includes the table names as keys, each associated with
a list of column names that are necessary for writing a SQL query to answer the
question. Be cautious about the foreign keys. 

For each aspect of the question, provide a clear and concise explanation of your
reasoning behind selecting the columns.
Do not include ```json in your response. Only output a json as your response.
        """

    return prompt


def select_relevant_columns_prompt_3(schema, evidence, question):
    """Step 1: LLM selects relevant columns from all tables."""
    prompt = f"""
    You are an expert and very smart data analyst.
    Your task is to examine the provided database schema, understand the posed
    question, and use the hint to pinpoint the specific columns within tables that
    are essential for crafting a SQL query to answer the question.
    Given the following database schema and a question, select the most relevant columns from all tables to write a sql query for the question.


    Schema:
    {schema}


This schema provides a detailed definition of the database’s structure,
including tables, their columns, primary keys, foreign keys, and any relevant
details about relationships or constraints.
We also provide some sample rows of each tables. This is a critical hint to identify the tables
that will be used in the SQL query.

    Question Information:
    {question}

    Hint: 
    {evidence}

The hint aims to direct your focus towards the specific elements of the
database schema that are crucial for answering the question effectively.

Task:
Based on the database schema, question, and hint provided, your task is to
determine the columns that should be used in the SQL query formulation.
For each of the tables, explain why the columns is necessary for
answering the question. Your explanation should be logical and concise,
demonstrating a clear understanding of the database schema, the question, and
the hint. Your goal is to select the columns from each table required to construct an SQL query that answers the question. 
To ensure high recall, include any column that might be relevant based on the original question, subquestions, or keywords 
such as columns for filtering, joining, or computing results. Be cautious about the foreign key contatints, if we need to join multiple tables. 
If you are confident that a column is irrelevant, discard it. Do not discard any tables.

    Please respond with a JSON object structured as follows:
{{
"chain of thought reasoning": "Your reasoning for selecting the columns, be
concise and clear.",
"table name1": ["column1", "column2", ...],
"table name2": ["column1", "column2", ...],
...
}}
Make sure your response includes the table names as keys, each associated with
a list of column names that are necessary for writing a SQL query to answer the original
question. Be cautious about the foreign keys. 

For each aspect of the question, provide a clear and concise explanation of your
reasoning behind selecting the columns.
Do not include ```json in your response. Only output a json as your response.
    """

    # response = call_llm(prompt)
    # return json.loads(response)  # Parse JSON response

    return prompt


def select_relevant_tables_prompt_2(schema, evidence, question):
    prompt = """
You are tasked with identifying the relevant tables and all their columns from a database schema needed to write an SQL query from a natural language question. The schema is provided as a dictionary where keys are table names and values are lists of column names (e.g., {"Employees": ["ID", "Name"]}). You will receive:
- The original question.
- A list of subquestions breaking down the original question into simpler parts.
- A list of keywords extracted from the question.
- An optional hint (if provided).
Your goal is to select the tables required to construct an SQL query that answers the question and include all columns from those tables. To ensure high recall, include any table that might be relevant based on the original question, subquestions, keywords, or hint, even if its relevance is uncertain. 
Output the result as a JSON-formatted dictionary where keys are the selected table names and values are their full column lists, like {"table1": ["col1", "col2"]}.

Here are some examples:

Example 1:
Schema: {"Employees": ["ID", "Name", "Salary", "DepartmentID"], "Departments": ["ID", "Name", "Location"]}
Original Question: "What are the names of employees?"
Subquestions: ["Which employees exist?", "What are their names?"]
Keywords: ["names", "employees"]
Hint: None
Output: {"Employees": ["ID", "Name", "Salary", "DepartmentID"]}

Example 2:
Schema: {"Employees": ["ID", "Name", "Salary", "DepartmentID"], "Departments": ["ID", "Name", "Location"]}
Original Question: "What is the average salary of employees in the sales department?"
Subquestions: ["Which employees are in the sales department?", "What are the salaries of those employees?", "What is the average of those salaries?"]
Keywords: ["average", "salary", "employees", "sales", "department"]
Hint: "Focus on department-related data"
Output: {"Employees": ["ID", "Name", "Salary", "DepartmentID"], "Departments": ["ID", "Name", "Location"]}

Example 3:
Schema: {"Orders": ["ID", "CustomerID", "Amount", "Date"], "Customers": ["ID", "Name", "City"]}
Original Question: "What is the total order amount for customers in Boston?"
Subquestions: ["Which customers are in Boston?", "Which orders belong to those customers?", "What is the total amount of those orders?"]
Keywords: ["total", "order", "amount", "customers", "Boston"]
Hint: None
Output: {"Orders": ["ID", "CustomerID", "Amount", "Date"], "Customers": ["ID", "Name", "City"]}

Now, identify the relevant tables and their columns for the following:
"""

    prompt += f"""
    Schema: {schema}
    
    Question Information: {question}

Hint: {evidence}

Please respond with a JSON object structured as follows:
{{
"chain of thought reasoning": "Your reasoning for selecting the columns, be
concise and clear.",
"table name1": ["column1", "column2", ...],
"table name2": ["column1", "column2", ...],
...
}}

Make sure your response includes the table names as keys, each associated with
a list of column names that are necessary for writing a SQL query to answer the original
question. Be cautious about the foreign keys. 

For each aspect of the question, provide a clear and concise explanation of your
reasoning behind selecting the columns.
Do not include ```json in your response. Only output a json as your response.
    """

    return prompt


def select_relevant_tables_prompt_3(schema, evidence, question):
    """Step 1: LLM selects relevant columns from all tables."""
    prompt = f"""
    You are an expert and very smart data analyst.
    Your task is to examine the provided database schema, understand the posed
    question, and use the hint to pinpoint the specific columns within tables that
    are essential for crafting a SQL query to answer the question.
    Given the following database schema and a question, select the most relevant tables to write a sql query for the question.


    Schema:
    {schema}


This schema provides a detailed definition of the database’s structure,
including tables, their columns, primary keys, foreign keys, and any relevant
details about relationships or constraints.
We also provide some sample rows of each tables. This is a critical hint to identify the tables
that will be used in the SQL query.

    Question Information:
    {question}

    Hint: 
    {evidence}

The hint aims to direct your focus towards the specific elements of the
database schema that are crucial for answering the question effectively.

Task:
Based on the database schema, question, and hint provided, your task is to
determine the tables that should be used in the SQL query formulation.
For each of the tables, explain why the columns is necessary for
answering the question. Your explanation should be logical and concise,
demonstrating a clear understanding of the database schema, the question, and
the hint. Your goal is to select the tables required to construct an SQL query that answers the question and include all columns from those tables. 
To ensure high recall, include any table that might be relevant based on the original question, subquestions, keywords, 
or hint, even if its relevance is uncertain. If you are confident that a table is irrelevant, discard it. Do not discard any columns.


    Please respond with a JSON object structured as follows:
{{
"chain of thought reasoning": "Your reasoning for selecting the columns, be
concise and clear.",
"table name1": ["column1", "column2", ...],
"table name2": ["column1", "column2", ...],
...
}}
Make sure your response includes the table names as keys, each associated with
a list of column names that are necessary for writing a SQL query to answer the original
question. Be causious about the foreign keys. 

For each aspect of the question, provide a clear and concise explanation of your
reasoning behind selecting the columns.
Do not include ```json in your response. Only output a json as your response.
    """

    # response = call_llm(prompt)
    # return json.loads(response)  # Parse JSON response

    return prompt

# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------
def decompose_question_prompt(question):
    prompt = f"""
You are tasked with decomposing a natural language question into smaller subquestions to help generate an SQL query from a database. 
Your goal is to break the question into simple, specific subquestions that together fully address the original question. Each subquestion should focus on a single aspect or step needed to answer the original question, such as identifying data, filtering, or calculating something.

Here are some examples:

Example 1:
Original Question: "What is the total revenue from orders placed in 2023?"
Subquestions:
1. "Which orders were placed in 2023?"
2. "What is the revenue for each of those orders?"
3. "What is the total of that revenue?"

Example 2:
Original Question: "Which employees work in departments located in New York?"
Subquestions:
1. "Which departments are located in New York?"
2. "Which employees work in those departments?"

Now, decompose the following question into subquestions. Provide the subquestions as a numbered list.

Original Question: "{question}"

Provide the subquestions in a comma separated python list without any explanation.
Do not include ```pyton in your response. Only output a python list as your response.
    """
    return prompt

def extract_keywords_prompt(question, evidence):
    prompt = f"""
    Objective: Analyze the given question and hint to identify and extract
keywords, keyphrases, and named entities. These elements are crucial for
understanding the core components of the inquiry and the guidance provided.
This process involves recognizing and isolating significant terms and phrases
that could be instrumental in formulating searches or queries related to the
posed question.

Instructions:
1. Read the Question Carefully: Understand the primary focus and specific
details of the question. Look for any named entities (such as organizations,
locations, etc.), technical terms, and other phrases that encapsulate important
aspects of the inquiry.
2. Analyze the Hint: The hint is designed to direct attention toward certain
elements relevant to answering the question. Extract any keywords, phrases, or
named entities that could provide further clarity or direction in formulating
an answer.
3. List Keyphrases and Entities: Combine your findings from both the question
and the hint into a single Python list. This list should contain:
- Keywords: Single words that capture essential aspects of the question or
hint.
- Keyphrases: Short phrases or named entities that represent specific concepts,
locations, organizations, or other significant details.
Ensure to maintain the original phrasing or terminology used in the question.

Task:
Given the following question and hint, identify and list all relevant keywords,
keyphrases, and named entities.

Question: {question}

Hint: {evidence}

Please provide your findings as a Python list, capturing the essence of both
the question and hint through the identified terms and phrases.
Only output the Python list, no explanations needed. Do not include ```pyton in your response. Only output a python list as your response.
"""
    return prompt

# for gemini ---
def decompose_question_prompt_2(question):
    prompt = f"""
You are tasked with decomposing a natural language question into smaller subquestions to help generate an SQL query from a database. 
Your goal is to break the question into simple, specific subquestions that together fully address the original question. Each subquestion should focus on a single aspect or step needed to answer the original question, such as identifying data, filtering, or calculating something.

Here are some examples:

Example 1:
Original Question: "What is the total revenue from orders placed in 2023?"
Subquestions:
1. "Which orders were placed in 2023?"
2. "What is the revenue for each of those orders?"
3. "What is the total of that revenue?"

Example 2:
Original Question: "Which employees work in departments located in New York?"
Subquestions:
1. "Which departments are located in New York?"
2. "Which employees work in those departments?"

Now, decompose the following question into subquestions. Provide the subquestions as a numbered list.

Question: {question}

Provide the subquestions in a json object without any explanation.
Please respond with a JSON object structured as follows:
{{
"Subquestions": list of subquestions.
}}

Do not include ```json in your response. Only output a json object as your response.
    """
    return prompt

def extract_keywords_prompt_2(question, evidence):
    prompt = f"""
    Objective: Analyze the given question and hint to identify and extract
keywords, keyphrases, and named entities. These elements are crucial for
understanding the core components of the inquiry and the guidance provided.
This process involves recognizing and isolating significant terms and phrases
that could be instrumental in formulating searches or queries related to the
posed question.

Instructions:
1. Read the Question Carefully: Understand the primary focus and specific
details of the question. Look for any named entities (such as organizations,
locations, etc.), technical terms, and other phrases that encapsulate important
aspects of the inquiry.
2. Analyze the Hint: The hint is designed to direct attention toward certain
elements relevant to answering the question. Extract any keywords, phrases, or
named entities that could provide further clarity or direction in formulating
an answer.
3. List Keyphrases and Entities: Combine your findings from both the question
and the hint into a single Python list. This list should contain:
- Keywords: Single words that capture essential aspects of the question or
hint.
- Keyphrases: Short phrases or named entities that represent specific concepts,
locations, organizations, or other significant details.
Ensure to maintain the original phrasing or terminology used in the question.

Task:
Given the following question and hint, identify and list all relevant keywords,
keyphrases, and named entities.

Question: {question}

Hint: {evidence}

Please provide your findings as a json file, capturing the essence of both
the question and hint through the identified terms and phrases. 


Please respond the keywords and keyphrases in a JSON object structured as follows:
{{
"keywords": list of keywords, keyphrases and entities. 
}}

Only output the json object, no explanations needed. Do not include ```json in your response. Only output a json object as your response.
"""
    return prompt

# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------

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

    # Read the existing JSON file
    with open(file_path, 'r') as json_file:
        data = json.load(json_file)

    # Append the new data
    data[question_id] = value

    # Write the updated data back to the JSON file
    with open(file_path, 'w') as json_file:
        json.dump(data, json_file, indent=4)

    print(f"Appended entry with question_id {question_id} to {file_path}")

# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------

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
# ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------


if __name__ == "__main__":
    # Example usage
    dataset_name = "micpst/bird"  # The dataset to load

    split = "dev"  # Assuming 'train' split exists; adjust if necessary
    # dataset_name = "xu3kev/BIRD-SQL-data-train"
    # split = "train"
    # n = 10  # Number of items to print
    # 15-65

    start = 200
    end = 400

    instance_ids = list(range(start, end))
    # print_first_n_items(dataset_name, split, n)

    dataset = load_dataset(dataset_name, split=split)

    number_of_samples = 0

    sum_slr_tf_tab = 0
    sum_fpr_tf_tab = 0
    sum_slr_tf_col = 0
    sum_fpr_tf_col = 0

    sum_slr_cf_tab = 0
    sum_fpr_cf_tab = 0
    sum_slr_cf_col = 0
    sum_fpr_cf_col = 0

    sum_slr_bi_tab = 0
    sum_fpr_bi_tab = 0
    sum_slr_bi_col = 0
    sum_fpr_bi_col = 0

    sum_bslr = 0
    sum_bfpr = 0
    # ---------------- -------------- --------- Output File -------------------- -------------------------- ----------------------
    # model_family = "gpt"
    # model_family = "gemini"
    model_family = "openrouter"
    print("Model Family: ", model_family)

    # f = open('bird_output/bidirectional_sl_Apr22_A_0-1533_qwen.csv', 'a')
    # f = open('bird_output/bidirectional_sl_Apr22_A_0-1533_gemini.csv', 'a')

    # f = open('bird_output/bidirectional_sl_May04_A_0-1533_wo-qaug-gpt-4o-mini-2.csv', 'a')
    # f = open('bird_output/bidirectional_sl_May04_A_0-1533_wo-qaug-gemini-2.csv', 'a')
    f = open('bird_output/bidirectional_sl_May04_A_0-1533_wo-qaug-deepseek-2.csv', 'a')
    # f = open('bird_output/bidirectional_sl_May04_A_0-1533_wo-qaug-qwen-2.csv', 'a')

    writer = csv.writer(f)

    # header = ['question_id', 'question', 'question_aug', 'db_id', 'gold_schema', 'bidirectional_schema', 'sql',
    #           'tab_first_schema', 'col_first_schema', 'bidirectiona_linking', 'gold_linking', 'tab_recall',
    #           'b_slr', 'b_fpr', 'tf_slr', 'tf_fpr', 'cf_slr', 'cf_fpr', 'missing_items']
    # writer.writerow(header)
    # ------------------ ------ ---------- --------------- ------------------------- ------------ ----------- ---------

    dev_gold_schema_path = "dev_gold_schema_lst.json"
    with open(dev_gold_schema_path, 'r') as file:
        dev_gold_schema = json.load(file)

    b_table_recalls = []
    b_table_fpr = []
    b_schema_recalls = []
    b_schema_fpr = []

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

            # ------------------ ------ ---------- --------------- ------------------------- ------------ -----------

            # data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x']
            # writer.writerow(data)
            # ----------- ---------- -------- Gold Schema --------------------------------
            print("-------------> Gold Schema Parsing <------------- ")
            # schema_json = parse_sqlite_create_tables_to_json(sql)

            # root_path = "../BIRD/bird_dev/card_games/card_games.sqlite"

            path = f"../BIRD/bird_dev/{db_id}/{db_id}.sqlite"
            schema = get_db_schema(path)
            # print(schema)
            schema_prompt = generate_schema_prompt(path, num_rows=4)
            # print("schema: ", schema_prompt)

            # prompt = pasre_ddl_prompt(schema)
            # # schema_dict = get_completion(prompt, temperature=0)
            # schema_dict = call_llm(prompt=prompt, temparature=0, model_type=model_family)
            #
            # try:
            #     schema_dict = json.loads(schema_dict)
            #     # print("schema_dict = ", schema_dict, "\n type(schema_dict) = ", type(schema_dict))
            # except:
            #     print("parse ddl error. ")
            #     continue
            # gold_tables, gold_columns = parse_sql(sql)
            #
            # gold_tables = list(gold_tables)
            # gold_columns = list(gold_columns)

            # print("Basic parser gold tab: ", gold_tables, "\ncol: ", gold_columns)

            gold_schema = dev_gold_schema[i]
            if gold_schema == {}:
                gold_schema = parse_sql_tables_columns_sqlglot(sql)
                print("----sql- golt: gschema----")

            gold_tables, gold_columns = parse_tables_and_columns_schema(gold_schema)

            print("gold_schema: ", gold_schema)

            if gold_schema == {}:
                print("gold schema parsing error!")

                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue

            # print("Gold Tables:", gold_tables, "\nGold Columns:", gold_columns)

            # ------------------ ------ ---------- --------------- ------------------------- ------------ -----------

            # -------- ------- -   Augmentation --------- ------------- -------------
            # print(" ------- -----------> Augmentation <------------------- -----------\n")
            # prompt = decompose_question_prompt(question)
            # # prompt = decompose_question_prompt_2(question)
            # # subquestions = get_completion(prompt, temperature=0)
            # subquestions = call_llm(prompt, temparature=0, model_type=model_family)
            #
            # prompt = extract_keywords_prompt(question, evidence)
            # # prompt = extract_keywords_prompt_2(question, evidence)
            # # keywords = get_completion(prompt, temperature=0)
            # keywords = call_llm(prompt, temparature=0, model_type=model_family)
            #
            # question_aug = "\nOriginal Question: " + question
            #
            # if subquestions is not None:
            #     question_aug = question_aug + "\nSubquestions: " + subquestions
            # if keywords is not None:
            #     question_aug = question_aug + "\nkeywords: " + keywords
            # ------------- ---------------------------- --------------------- -------------


            # question_aug = "\nOriginal Question: " + question + "\nSubquestions: " + subquestions + \
            #            "\nkeywords: " + keywords

            question_aug = "\nOriginal Question: " + question

            # prompt = condition_extraction_prompt(question, evidence)
            # conditions = call_llm(prompt, temparature=0, model_type=model_family)
            #
            # question = "\nOriginal Question: " + question + "\nSubquestions: " + subquestions + \
            #            "\nkeywords: " + keywords+"\nConditions: "+conditions

            print("Question Augmentatoin: ", question_aug)
            # ------------------ ------ ---------- --------------- ------------------------- ------------ -----------


            # ---------- ----------  -------------------- Table First ---------------------------
            print(" ------- -----------> Table First SL <------------------- -----------\n")
            # prompt = schema_linking_prompt_tc(question, schema_dict)
            # schema_linking_tc_response = get_completion(prompt, temperature=0.2)
            # # print("schema_linking_tc_response: ", schema_linking_tc_response)
            # prompt = select_relevant_tables_prompt_2(schema, evidence, question)
            # prompt = select_relevant_columns_prompt_2(schema_dict, evidence, question)

            prompt = select_relevant_tables_prompt_3(schema_prompt, evidence, question_aug)
            filtered_tables = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)

            if filtered_tables is not None:
                filtered_tables = filtered_tables.strip('```json\n').strip('```').strip()
            else:
                print("LLM call failed or returned no content.")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue
            # filtered_tables = filtered_tables.strip('```json\n').strip('```').strip()

            prompt = select_relevant_columns_prompt_2(filtered_tables, evidence, question_aug)
            final_selection = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)

            if final_selection is not None:
                final_selection = final_selection.strip('```json\n').strip('```').strip()
            else:
                print("LLM call failed or returned no content.")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue

            try:
                tab_col_schema, tc_tables, tc_columns = parse_tables_and_columns_from_llm_response(final_selection)
                print("Tables First Schema: \n", tab_col_schema)
            except:
                print("Table First SL parsing error.")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue

            # final_selection = final_selection.strip('```json\n').strip('```').strip()
            # print("Final Table Selection response:\n", final_selection)


            # ---------------------- ------ ---------- Column First ----------------------- ---------------
            print(" ------- -----------> Column First SL <------------------- -----------\n")
            # prompt = select_relevant_columns_prompt_2(schema, evidence, question)
            # prompt = select_relevant_columns_prompt_2(schema_dict, evidence, question)
            prompt = select_relevant_columns_prompt_3(schema_prompt, evidence, question_aug)
            filtered_columns = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)
            # filtered_columns = filtered_columns.strip('```json\n').strip('```').strip()

            if filtered_tables is not None:
                filtered_tables = filtered_tables.strip('```json\n').strip('```').strip()
            else:
                print("LLM call failed or returned no content.")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue


            prompt = select_relevant_tables_prompt_2(filtered_columns, evidence, question_aug)
            final_selection = call_llm(prompt=prompt, temparature=0.2, model_type=model_family)

            if final_selection is not None:
                final_selection = final_selection.strip('```json\n').strip('```').strip()
            else:
                print("LLM call failed or returned no content.")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue

            # final_selection = final_selection.strip('```json\n').strip('```').strip()
            # print("Final Table Selection response:\n", final_selection)
            # print("------------------")

            try:
                col_tab_schema, ct_tables, ct_columns = parse_tables_and_columns_from_llm_response(final_selection)
                print("Column First Schema: \n", col_tab_schema)
            except:
                print("Column First SL parsing error.")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue
            print("------------------")

            # -------------------------------------------------------------------------------------

            try:
                bidirectional_schema = merge_table_dicts(tab_col_schema, col_tab_schema)
                print("Bidirectional Schema: \n", bidirectional_schema)
            except:
                print("Bidirectiona Schema Mearging - exception!!")
                data = [question_id, 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x', 'x',
                        'x', 'x']
                writer.writerow(data)
                continue

            table_first_tables, table_first_columns = parse_tables_and_columns_schema(tab_col_schema)

            column_first_tables, column_first_columns = parse_tables_and_columns_schema(col_tab_schema)

            bidirectional_tables, bidirectional_columns = parse_tables_and_columns_schema(bidirectional_schema)
            # print("Bidirectiona Tab: ", bidirectional_tables, "\nbidirectional col: ", bidirectional_columns)

            gold_linking = schema_to_list(gold_schema)
            tab_col_linking = schema_to_list(tab_col_schema)
            col_tab_linking = schema_to_list(col_tab_schema)

            bidirectional_linking = schema_to_list(bidirectional_schema)
            print("------------------")
            missing_items = set(gold_linking) - set(bidirectional_linking)
            print("\nmissing items: ", missing_items)

            number_of_samples += 1
            # -------------------------------------------------------------------------------------

            print("----------------------------")
            print("------------> Table First SL Performance <----------------")

            slr_tf_tab, fpr_tf_tab = calculate_recall_fpr(table_first_tables, gold_tables)
            slr_tf_col, fpr_tf_col = calculate_recall_fpr(tab_col_linking, gold_linking)

            sum_slr_tf_tab += slr_tf_tab
            sum_fpr_tf_tab += fpr_tf_tab

            sum_slr_tf_col += slr_tf_col
            sum_fpr_tf_col += fpr_tf_col

            tf_slr = round(slr_tf_col, 4)
            tf_fpr = round(fpr_tf_col, 4)

            print("Table: SLR: ", round(slr_tf_tab, 4), "   FPR: ", round(fpr_tf_tab, 4))
            print("Table: Avg SLR: ", round(sum_slr_tf_tab / number_of_samples, 4),
                  "   Avg FPR: ", round(sum_fpr_tf_tab / number_of_samples, 4))
            #
            print("Col: SLR: ", round(slr_tf_col, 4), "   FPR: ", round(fpr_tf_col, 4))
            print("Col: Avg SLR: ", round(sum_slr_tf_col / number_of_samples, 4),
                  "   Avg FPR: ", round(sum_fpr_tf_col / number_of_samples, 4))

            # ------------------------------- -------------------- ---------------------------
            print("------------> Column First SL Performance <----------------")
            slr_cf_tab, fpr_cf_tab = calculate_recall_fpr(column_first_tables, gold_tables)
            slr_cf_col, fpr_cf_col = calculate_recall_fpr(col_tab_linking, gold_linking)

            sum_slr_cf_tab += slr_cf_tab
            sum_fpr_cf_tab += fpr_cf_tab

            sum_slr_cf_col += slr_cf_col
            sum_fpr_cf_col += fpr_cf_col

            cf_slr = round(slr_cf_col, 4)
            cf_fpr = round(fpr_cf_col, 4)

            print("Table: SLR: ", round(slr_cf_tab, 4), "   FPR: ", round(fpr_cf_tab, 4))
            print("Table: Avg SLR: ", round(sum_slr_cf_tab / number_of_samples, 4),
                  "   Avg FPR: ", round(sum_fpr_cf_tab / number_of_samples, 4))
            #
            print("Col: SLR: ", round(slr_cf_col, 4), "   FPR: ", round(fpr_cf_col, 4))
            print("Col: Avg SLR: ", round(sum_slr_cf_col / number_of_samples, 4),
                  "   Avg FPR: ", round(sum_fpr_cf_col / number_of_samples, 4))

            # -------------------------------------------- ----------------------------------

            slr_bi_tab, fpr_bi_tab = calculate_recall_fpr(bidirectional_tables, gold_tables)
            slr_bi_col, fpr_bi_col = calculate_recall_fpr(bidirectional_columns, gold_columns)

            sum_slr_bi_tab += slr_bi_tab
            sum_fpr_bi_tab += fpr_bi_tab

            sum_slr_bi_col += slr_bi_col
            sum_fpr_bi_col += fpr_bi_col

            print("------------> Bidirectional SL Performance <----------------")
            print("Table: SLR: ", round(slr_bi_tab, 4), "   FPR: ", round(fpr_bi_tab, 4))
            print("Table: Avg SLR: ", round(sum_slr_bi_tab / number_of_samples, 4),
                  "   Avg FPR: ", round(sum_fpr_bi_tab / number_of_samples, 4))
            #
            print("Col: SLR: ", round(slr_bi_col, 4), "   FPR: ", round(fpr_bi_col, 4))
            print("Col: Avg SLR: ", round(sum_slr_bi_col / number_of_samples, 4),
                  "   Avg FPR: ", round(sum_fpr_bi_col / number_of_samples, 4))
            #
            print("------------------")

            b_slr, b_fpr = calculate_recall_fpr(bidirectional_linking, gold_linking)

            b_table_recalls.append(slr_bi_tab)
            b_table_fpr.append(fpr_bi_tab)
            b_schema_recalls.append(b_slr)
            b_schema_fpr.append(b_fpr)

            print("T-SLR: ", slr_bi_tab, "T-FPR: ", fpr_bi_tab)
            print("SLR: ", b_slr, "FPR: ", b_fpr)

            print("------------------")

            avg_table_recall = sum(b_table_recalls) / len(b_table_recalls)
            avg_schema_recall = sum(b_schema_recalls) / len(b_schema_recalls)
            avg_table_fpr = sum(b_table_fpr) / len(b_table_fpr)
            avg_schema_fpr = sum(b_schema_fpr) / len(b_schema_fpr)

            print(f"Average Table Recall: {avg_table_recall:.4f}")
            print(f"Average Table FPR: {avg_table_fpr:.4f}")
            print(f"Average Schema Recall: {avg_schema_recall:.4f}")
            print(f"Average Schema FPR: {avg_schema_fpr:.4f}")
            print("------------------\n")
            print("Number of Sample: ", number_of_samples)
            print("------------------\n")

            # ------------ -------- --------- -------- ------- -------------
            data = [question_id, question, question_aug, db_id, gold_schema, bidirectional_schema, sql,
                    tab_col_schema, col_tab_schema, bidirectional_linking, gold_linking, slr_bi_tab, b_slr, b_fpr,
                    tf_slr, tf_fpr, cf_slr, cf_fpr, missing_items]
            writer.writerow(data)
            # ----------

            # output_dta = [i, question, db_id, req_tab_sentEmbad, req_tab_LSH, req_tab_DPR, top_tables_list, req_tab_LLM, llm_cot_tab_1, sl_cot_tables,
            #           sl_cot_columns, ct_sl_cot_tables, ct_sl_cot_columns, llm_2_3_combined_tables, llm_2_3_combined_cols, gold_tables, gold_columns, sql]
            # writer.writerow(output_dta)

            # --------------------

    f.close()
