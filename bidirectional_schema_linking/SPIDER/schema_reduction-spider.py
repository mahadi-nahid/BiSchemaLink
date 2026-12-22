import pandas as pd
import json
import ast

# Load the main CSV file
# df = pd.read_csv("spider-outputs/bidirectional_sl_May08_spider_qwen.csv", quotechar='"', skipinitialspace=True)
# df = pd.read_csv("spider-outputs/bidirectional_sl_May08_spider_gpt_4o_mini.csv", quotechar='"', skipinitialspace=True)
# df = pd.read_csv("spider-outputs/bidirectional_sl_May08_spider_gemini.csv", quotechar='"', skipinitialspace=True)
df = pd.read_csv("spider-outputs/bidirectional_sl_May08_spider_deepseek.csv", quotechar='"', skipinitialspace=True)

# df = df[53:]
# Load full schema dictionary
with open("spider-outputs/all_db_schemas.json", 'r') as f:
    full_schema_data = json.load(f)

# Define schema fields to analyze
schema_fields = ['gold_schema', 'bidirectional_schema', 'tab_first_schema', 'col_first_schema']

# Function to compute table and column counts from a dict string
def get_table_column_counts(schema_str):
    try:
        schema_dict = ast.literal_eval(schema_str)
        if isinstance(schema_dict, dict):
            num_tables = len(schema_dict)
            num_columns = sum(len(cols) for cols in schema_dict.values())
            return num_tables, num_columns
    except:
        pass
    return 0, 0

# Function to count from a dict (used for full_schema)
def count_tables_columns_from_dict(schema_dict):
    if isinstance(schema_dict, dict):
        num_tables = len(schema_dict)
        num_columns = sum(len(cols) for cols in schema_dict.values())
        return num_tables, num_columns
    return 0, 0

# Initialize new columns
for field in schema_fields:
    df[f'{field}_num_tables'] = 0
    df[f'{field}_num_columns'] = 0

df['full_schema_num_tables'] = 0
df['full_schema_num_columns'] = 0

# Process each row
for idx, row in df.iterrows():
    db_id = row['db_id']
    full_schema = full_schema_data.get(db_id, {})

    full_tables, full_columns = count_tables_columns_from_dict(full_schema)
    df.at[idx, 'full_schema_num_tables'] = full_tables
    df.at[idx, 'full_schema_num_columns'] = full_columns

    for field in schema_fields:
        tables, columns = get_table_column_counts(row[field])
        df.at[idx, f'{field}_num_tables'] = tables
        df.at[idx, f'{field}_num_columns'] = columns

        # % reduction vs full schema
        if full_tables > 0:
            df.at[idx, f'{field}_table_reduction_%'] = round(100 * (full_tables - tables) / full_tables, 2)
        else:
            df.at[idx, f'{field}_table_reduction_%'] = None

        if full_columns > 0:
            df.at[idx, f'{field}_column_reduction_%'] = round(100 * (full_columns - columns) / full_columns, 2)
        else:
            df.at[idx, f'{field}_column_reduction_%'] = None

# Display key results
# print(df[[
#     'question_id', 'db_id',
#     'full_schema_num_tables', 'full_schema_num_columns',
#     *[f"{field}_num_tables" for field in schema_fields],
#     *[f"{field}_num_columns" for field in schema_fields],
#     *[f"{field}_table_reduction_%" for field in schema_fields],
#     *[f"{field}_column_reduction_%" for field in schema_fields],
# ]])

# Optionally save the updated DataFrame
# df.to_csv("spider-outputs/schema_reduction_vs_full_spider-gpt_4o_mini.csv", index=False)
# df.to_csv("spider-outputs/schema_reduction_vs_full_spider-gemini-200.csv", index=False)
df.to_csv("spider-outputs/schema_reduction_vs_full_spider-deepseek.csv", index=False)
# df.to_csv("spider-outputs/schema_reduction_vs_full_spider-gpt-4o-mini-200.csv", index=False)