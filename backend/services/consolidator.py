import os


def consolidate_txt_files(txt_dir, output_file):
    """Consolidate all TXT files into one file."""
    print(f"Consolidating TXT files into: {output_file}")

    txt_files = [
        filename
        for filename in os.listdir(txt_dir)
        if filename.endswith(".txt") and filename != "__CONSOLIDATED_TRANSCRIPTIONS.txt"
    ]
    print(f"Found {len(txt_files)} TXT files to consolidate")

    consolidated_content = []

    for txt_file in sorted(txt_files):
        txt_path = os.path.join(txt_dir, txt_file)
        with open(txt_path, "r", encoding="utf-8") as file:
            content = file.read()
            consolidated_content.append(content)
            consolidated_content.append("\n\n")

    with open(output_file, "w", encoding="utf-8") as outfile:
        outfile.write("\n".join(consolidated_content))
