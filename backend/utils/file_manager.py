import os


def cleanup_directories(*dir_paths):
    for dir_path in dir_paths:
        if os.path.exists(dir_path):
            for filename in os.listdir(dir_path):
                file_path = os.path.join(dir_path, filename)
                if os.path.isfile(file_path):
                    os.unlink(file_path)
