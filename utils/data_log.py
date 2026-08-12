import pandas as pd
import os
import numpy as np
import logging
from datetime import datetime

def log_data_to_csv(data, csv_file):
    """
    Log data to a CSV file.
    
    Parameters:
    - data: List of dictionaries containing the data to log.
    - csv_file: Path to the CSV file where the data will be logged.
    """
    # Create a DataFrame from the data
    df = pd.DataFrame(data)
    
    # Check if the CSV file already exists
    if os.path.exists(csv_file):
        # Append to the existing CSV file
        df.to_csv(csv_file, mode='a', header=False, index=False)
    else:
        # Create a new CSV file
        df.to_csv(csv_file, index=False)
        


# Configure logging for better debugging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# Create log directory if it doesn't exist
log_dir = "./log/process/"
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

# Configure detailed logging
log_filename = os.path.join(log_dir, f"reasoning_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

# Create formatter with detailed information
formatter = logging.Formatter(
    '%(asctime)s.%(msecs)03d | %(levelname)-8s | %(threadName)-15s | %(funcName)-20s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

# File handler
file_handler = logging.FileHandler(log_filename, encoding='utf-8')
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(formatter)

# Console handler
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(formatter)

# Configure main logger
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
logger.addHandler(file_handler)
logger.addHandler(console_handler)

def log_timestamp(message, level=logging.INFO):
    """Helper function to log with precise timestamp"""
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]  # microseconds to milliseconds
    logger.log(level, f"[{timestamp}] {message}")
