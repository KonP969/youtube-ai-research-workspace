import os
import re


def process_vtt_to_txt(vtt_dir, output_dir):
    """Convert VTT files to cleaned TXT files."""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    for filename in os.listdir(vtt_dir):
        if filename.endswith(".vtt"):
            vtt_path = os.path.join(vtt_dir, filename)
            title = os.path.splitext(filename)[0]
            txt_content = clean_vtt_file(vtt_path, title)
            txt_filename = f"{title}.txt"
            txt_path = os.path.join(output_dir, txt_filename)

            with open(txt_path, "w", encoding="utf-8") as txt_file:
                txt_file.write(txt_content)


def clean_vtt_file(vtt_file_path, title):
    """Clean up a VTT file and return the content as plain text."""
    with open(vtt_file_path, "r", encoding="utf-8") as file:
        lines = file.readlines()

    text_lines = [f"Title: {title}\n"]
    previous_line = None

    for line in lines:
        if re.match(r"^\d{2}:\d{2}:\d{2}\.\d{3} --> ", line.strip()):
            continue

        cleaned_line = re.sub(r"<[^>]+>", "", line).strip()
        if cleaned_line and not cleaned_line.startswith(("WEBVTT", "NOTE", "Kind:", "Language:")):
            if cleaned_line != previous_line:
                text_lines.append(cleaned_line)
            previous_line = cleaned_line

    text_lines.append("\n----------------------------------------------------------\n")
    return "\n".join(text_lines)
