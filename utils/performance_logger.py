import time
from functools import wraps
import os

def add_date_timestamp(loggerFile):
    with open(loggerFile, 'a') as file:
        timestamp = time.strftime('%Y-%m-%d %H:%M:%S')
        milliseconds = int((time.time() % 1) * 1000) 
        file.write(f"[{timestamp}.{milliseconds:04d}] ")

def log_prompt_character_count(loggerFile, prompt_character_count):
    with open(loggerFile, 'a') as file:
        file.write(f"Prompt character count = {prompt_character_count}, ")

def ensure_log_file_exists(loggerFile):
    """Check if the file exists, otherwise create it."""
    if not os.path.exists(loggerFile):
        with open(loggerFile, 'w') as file:
            file.write(f"")


def timed(loggerFile):
    """This decorator prints the execution time for the decorated function and logs it to a specified file with timestamps."""

    ensure_log_file_exists(loggerFile)

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            add_date_timestamp(loggerFile)
            
            start_time = time.time()
            result = func(*args, **kwargs)
            end_time = time.time()
            time_taken = end_time - start_time

            with open(loggerFile, 'a') as file:
                if isinstance(result, str) and len(result) > 0:
                    file.write(f"Response character count = {len(result)}, ")
                file.write(f"Time = {time_taken:.4f} seconds.\n")

            return result

        return wrapper

    return decorator

