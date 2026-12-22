def convert_space_to_tab(input_file, output_file):
    with open(input_file, 'r') as infile, open(output_file, 'w') as outfile:
        for line in infile:
            line = line.strip()
            if not line:
                continue
            # Split from the right, max 1 split, to handle queries with spaces
            sql_query, db_id = line.rsplit(' ', 1)
            outfile.write(f"{sql_query}\t{db_id}\n")

# Usage
input_filename = 'aligned_pred_gold_gpt.txt'     # Replace with your input file name
output_filename = 'tab_output_pred_gold_gpt.txt'   # Replace with your output file name
convert_space_to_tab(input_filename, output_filename)