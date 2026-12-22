import pandas as pd
import json
import ast

# --------- Config: filenames ---------
# CSV_PATH = "bidirectional_sl_Apr19_A_0_1533_gpt_4o_mini.csv"        # your CSV file
CSV_PATH = "bidirectional_sl_Apr22_A_0-1533_gemini.csv"
SCHEMA_JSON_PATH = "full_schema_bird_1.json"          # full DB schema
OUTPUT_CSV = "EVAL_schema_linking_with_metrics_F6.csv"


# --------- Helpers ---------
def parse_list_field(s):
    """Parse list-like string fields. If empty/NaN → []"""
    if pd.isna(s):
        return []
    s = str(s).strip()
    if not s:
        return []
    try:
        return ast.literal_eval(s)
    except Exception:
        return [s]


def normalize_item_str(item: str) -> str:
    """Normalize 'table.column' → lower-case and strip spaces."""
    return str(item).strip().lower()


def build_db_schemas(full_schema_json):
    """
    Convert JSON structure into:
       db_schemas[db_id] = set("table.column")
    """
    db_schemas = {}
    for db_name, tables in full_schema_json.items():
        items = set()
        for table_name, cols in tables.items():
            for col in cols:
                items.add(f"{table_name}.{col}".lower().strip())
        db_schemas[db_name] = items
    return db_schemas


# --------- Load schema JSON ---------
with open(SCHEMA_JSON_PATH, "r", encoding="utf-8") as f:
    full_schema = json.load(f)

db_schemas = build_db_schemas(full_schema)

# --------- Load CSV ---------
df = pd.read_csv(CSV_PATH)

# --------- Compute metrics per row ---------
rows = []
total_tp = total_fp = total_fn = total_tn = 0

for _, row in df.iterrows():
    db_id = row["db_id"]

    universe = db_schemas.get(db_id, set())
    if not universe:
        # skip rows with no schema
        continue

    gold_raw = parse_list_field(row["gold_linking"])
    pred_raw = parse_list_field(row["bidirectiona_linking"])

    gold = {normalize_item_str(x) for x in gold_raw}
    pred = {normalize_item_str(x) for x in pred_raw}

    tp = len(pred & gold)
    fp = len(pred - gold)
    fn = len(gold - pred)
    negatives = universe - gold
    tn = len(negatives - pred)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

    # ------ F6 Score ------
    # F6 = (37 * P * R) / (36P + R)
    if precision == 0 and recall == 0:
        f6 = 0.0
    else:
        f6 = (37 * precision * recall) / (36 * precision + recall)

    total_tp += tp
    total_fp += fp
    total_fn += fn
    total_tn += tn

    rows.append({
        "question_id": row["question_id"],
        "db_id": db_id,
        "precision": precision,
        "recall": recall,
        "fpr": fpr,
        "f6": f6,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    })


metrics_df = pd.DataFrame(rows)

# --------- Macro averages ---------
macro_precision = metrics_df["precision"].mean()
macro_recall = metrics_df["recall"].mean()
macro_fpr = metrics_df["fpr"].mean()
macro_f6 = metrics_df["f6"].mean()

# --------- Micro averages ---------
micro_precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0
micro_recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0
micro_fpr = total_fp / (total_fp + total_tn) if (total_fp + total_tn) > 0 else 0

# Micro F6
if micro_precision == 0 and micro_recall == 0:
    micro_f6 = 0.0
else:
    micro_f6 = (37 * micro_precision * micro_recall) / (36 * micro_precision + micro_recall)


# --------- Print results ---------
print("Macro-averaged metrics:")
print(f"  Precision: {macro_precision:.4f}")
print(f"  Recall   : {macro_recall:.4f}")
print(f"  FPR      : {macro_fpr:.6f}")
print(f"  F6       : {macro_f6:.4f}")

print("\nMicro-averaged metrics:")
print(f"  Precision: {micro_precision:.4f}")
print(f"  Recall   : {micro_recall:.4f}")
print(f"  FPR      : {micro_fpr:.6f}")
print(f"  F6       : {micro_f6:.4f}")

# --------- Save final table ---------
out_df = df.merge(metrics_df, on=["question_id", "db_id"], how="left")
out_df.to_csv(OUTPUT_CSV, index=False)
print(f"\nSaved per-question metrics to: {OUTPUT_CSV}")