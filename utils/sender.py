import json
import struct
from typing import Dict, Any, Optional
from datetime import datetime
import os


def encode_json_audio(json_data: Dict[Any, Any], audio_file_path: Optional[str] = None) -> bytes:
    json_bytes = json.dumps(json_data).encode('utf-8')
    json_length = len(json_bytes)
    
    if audio_file_path:
        with open(audio_file_path, 'rb') as f:
            audio_data = f.read()
        audio_length = len(audio_data)
        
        message = (
            struct.pack('!B', 1) +
            struct.pack('!I', json_length) +
            struct.pack('!I', audio_length) +
            json_bytes +
            audio_data
        )
    else:
        message = (
            struct.pack('!B', 0) +
            struct.pack('!I', json_length) +
            json_bytes
        )
    
    print("encoded json + audio")
    return message  


def send_combined(json_path, audio_path):
    
    with open(json_path, 'r') as file:
        json_data = json.load(file)

    combined_message = encode_json_audio(json_data, audio_path)
    
    # Save to a temporary file
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    temp_location = r"./output/"
    os.makedirs(temp_location, exist_ok=True)

    filelocation = f"{temp_location}_combined_{timestamp}.bin"
    
    with open(filelocation, "wb") as f:
        f.write(combined_message)
    
    print(f"temporary filename = {filelocation}")
    
    # send_ws_audio_and_json(filelocation)
    # combined_message = encode_json_audio(json_data)
    
    print("Sent combined data to client")
    
    return filelocation
    