import json

# === CONFIGURATION ===

sql_file_path = "spider/dev_gold.sql"  # SQL file with gold answers


# model = "gpt"
# json_files = {
#     "gold": "spider-outputs/spider_sql_run_sql_gen_May15_B_gpt_4o_mini_gold.json",
#     "full": "spider-outputs/spider_sql_run_sql_gen_May15_B_gpt_4o_mini_full.json",
#     "ret": "spider-outputs/spider_sql_run_sql_gen_May15_B_gpt_4o_mini_ret.json",
# }

# model = "gpt-updated"
# json_files = {
#     "gold": "spider-outputs/spider_sql_run_sql_gen_May17_B_gpt-updated_gold.json",
#     "full": "spider-outputs/spider_sql_run_sql_gen_May17_B_gpt-updated_full.json",
#     "ret": "spider-outputs/spider_sql_run_sql_gen_May17_B_gpt-updated_ret.json",
# }

#
# model = "gemini"
# json_files = {
#     "gold": "spider-outputs/spider_sql_run_sql_gen_May17_B_gemini_gold.json",
#     "full": "spider-outputs/spider_sql_run_sql_gen_May17_B_gemini_full.json",
#     "ret": "spider-outputs/spider_sql_run_sql_gen_May17_B_gemini_ret.json",
# }


# model = "deepseek"
# json_files = {
#     "gold": "spider-outputs/spider_sql_run_sql_gen_May17_B_deepseek_gold.json",
#     "full": "spider-outputs/spider_sql_run_sql_gen_May17_B_deepseek_full.json",
#     "ret": "spider-outputs/spider_sql_run_sql_gen_May17_B_deepseek_ret.json",
# }

model = "qwen"
json_files = {
    "gold": "spider-outputs/spider_sql_run_sql_gen_May17_B_qwen_gold.json",
    "full": "spider-outputs/spider_sql_run_sql_gen_May17_B_qwen_full.json",
    "ret": "spider-outputs/spider_sql_run_sql_gen_May17_B_qwen_ret.json",
}

# --------- ---------------------------- ----------------- ----------------- -------------

output_gold_txt = f"aligned_gold-{model}.txt"


output_pred_txts = {
    method: f"aligned_pred_{method}_{model}.txt" for method in json_files
}

# === LOAD SQL FILE ===
with open(sql_file_path, 'r') as f:
    sql_lines = f.readlines()

# === LOAD FIRST JSON TO EXTRACT LINE NUMBERS ===
with open(list(json_files.values())[0], 'r') as f:
    reference_json = json.load(f)
    sorted_line_nums = sorted([int(k) for k in reference_json])

# === EXTRACT GOLD ANSWERS ===
gold_output = []
for idx in sorted_line_nums:
    if idx < len(sql_lines):
        gold_output.append(sql_lines[idx].strip())

# === WRITE GOLD TXT FILE ===
with open(output_gold_txt, 'w') as f:
    for line in gold_output:
        f.write(line + "\n")

print(f"Gold file saved to {output_gold_txt}")

# === PROCESS EACH JSON FILE AND WRITE PREDICTED TXT FILE ===
for method, path in json_files.items():
    with open(path, 'r') as f:
        data = json.load(f)

    pred_output = []
    for idx in sorted_line_nums:
        value = data[str(idx)]
        # pred_sql = value.split(";")[0].strip()
        # pred_output.append(pred_sql)
        pred_output.append(value)

    with open(output_pred_txts[method], 'w') as f:
        for line in pred_output:
            f.write(line + "\n")

    print(f"Predicted file for {method} saved to {output_pred_txts[method]}")

    s = ""
    print('	', ord('	'))
    print(" ", ord(' '))
