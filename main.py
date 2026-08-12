from datetime import datetime
from typing import IO
from pathlib import Path
from tempfile import NamedTemporaryFile
import shutil
from fastapi import FastAPI, File, Header, Depends, UploadFile, HTTPException, BackgroundTasks
from openai import OpenAI
from pydantic import BaseModel
from starlette import status
from fastapi.middleware.cors import CORSMiddleware
from utils.asr import transcribe
from utils.data_format import (
    action_data_format,
    conversation_follower_data_format,
    tailoring_data_format,
    talk_data_format,
)
from utils.emotion_recognition import predict_emotion
from utils.knowledge_db import crawl_and_save_to_rag, suggest_urls_for_persona
from utils.llm import (
    describe_images,
    generate,
    generate_response_rag,
)
from utils.tts import generate_speech, ssml_formatter
from utils.prompts import (
    image_describe_system_prompt,
    tailoring_system_prompt,
    talk_system_prompt,
    action_system_prompt,
    script_prompt,
    conversation_follower_better_system_prompt,
    
)
from contextlib import asynccontextmanager
import torch
import ssl
from transformers import (
    WhisperProcessor,
    WhisperForConditionalGeneration,
    AutoModelForAudioClassification,
    AutoFeatureExtractor,
)
from fastapi_utils.tasks import repeat_every
from websocket import create_connection, WebSocketApp
import librosa
import logging
import json
import threading
import os
from utils.llm import API_KEY
from concurrent.futures import ThreadPoolExecutor
from utils.data_log import log_data_to_csv, log_timestamp
from utils.experiment_controller import ExperimentController
from tempfile import NamedTemporaryFile
from typing import IO
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import logging
from utils.sender import send_combined
from utils.scripts import json_giant_humanoid, build_action_json_based_on_agent_condition, scenebuilder



executor = ThreadPoolExecutor(max_workers=10)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

device = "cuda:0" if torch.cuda.is_available() else "cpu"

ws_url = "ws://0.0.0.0:8080/ws"
client_id = "101"


async def valid_content_length(content_length: int = Header(..., lt=60_000_000)):
    return content_length

origins = ["*"]

ml_models = {}
queue = {"image": [], "audio": [], "json": []}
memory = {}
voice_map = {"male": "en-US-GuyNeural", "female": "en-US-JennyNeural"}
experiment_controller = ExperimentController()
thread_semaphore = threading.Semaphore(4)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load the ML model
    ml_models["asr_model"] = WhisperForConditionalGeneration.from_pretrained(
        "openai/whisper-tiny"
    )
    ml_models["asr_processor"] = WhisperProcessor.from_pretrained("openai/whisper-tiny")
    ml_models["emotion_model"] = AutoModelForAudioClassification.from_pretrained(
        "firdhokk/speech-emotion-recognition-with-openai-whisper-large-v3"
    )
    ml_models["feature_extractor"] = AutoFeatureExtractor.from_pretrained(
        "firdhokk/speech-emotion-recognition-with-openai-whisper-large-v3",
        do_normalize=True,
    )
    memory["context"] = ""
    memory["scene_des"] = ""
    memory["persona"] = ""
    memory["gender"] = "male"  # change to female if the starting gender is female
    # changes
    memory["appearance"] = memory["gender"]
    memory["visible_appearance"] = memory["gender"]
    memory["previous_appearance"] = memory["gender"]
    memory["size"] = {"x": 1.0, "y": 1.0, "z": 1.0}
    memory["voice"] = memory[
        "gender"
    ]  # change to female if the starting gender is female

    memory["audio_timer"] = 0
    memory["role"] = ""
    memory["script"] = ""
    memory["agent_turn"] = False
    memory["voice_style"] = "Friendly"
    memory["conversation"] = []
    memory["status"] = "ready"
    memory["session_start_time"] = ""
    memory["object_location"] = json.dumps({})
    memory["json_filename"] = []
    memory["audio_filename"] = []
    memory["processed_audio_files"] = []
    memory["last_message_length"] = 0
    memory["agent_big_five"] = {
        "openness": 0,
        "conscientiousness": 0,
        "extraversion": 0,
        "agreeableness": 0,
        "neuroticism": 0,
    }
    memory["agent_condition"] = ""
    memory["script_selector"] = ""
    memory["users_in_vr"] = []
    memory["current_user"] = ""
    memory["agent_big_five_persona"] = ""
    await check_queue()
    await reasoning()
    await process_images()
    yield
    # Clean up the ML models and release the resources
    ml_models.clear()
    queue.clear()
    memory.clear()


def reset_app():
    memory["context"] = ""
    memory["scene_des"] = ""
    memory["persona"] = ""
    memory["conversation"].clear()
    memory["status"] = "ready"
    memory["object_location"] = json.dumps({})
    memory["processed_audio_files"].clear()
    memory["json_filename"].clear()
    # memory["audio_filename"] = []
    memory["session_start_time"] = ""
    queue["image"].clear()
    queue["audio"].clear()
    queue["json"].clear()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def size_updater(size_dict, new_size):

    scaling_map = {"bigger": 1.25, "smaller": 0.8}

    if new_size.lower() == "normal":
        for key in size_dict:
            size_dict[key] = 1.01
    elif new_size.lower() == "bigger" or new_size.lower() == "smaller":
        scale_factor = scaling_map.get(new_size.lower(), 1.0)

        for key in size_dict:
            size_dict[key] *= scale_factor
            size_dict[key] = round(size_dict[key], 2)
    else:
        size_dict = memory["size"]
    return size_dict

def appearance_visibility(current_appearance):
    previous_appearance = memory["appearance"]
    if current_appearance and current_appearance in [
        "male",
        "female",
        "abstract",
        "teddy_bear",
    ]:
        memory["previous_appearance"] = previous_appearance
        memory["visible_appearance"] = current_appearance
        memory["appearance"] = current_appearance
    elif current_appearance and current_appearance in ["invisible"]:
        memory["appearance"] = current_appearance
    elif current_appearance and current_appearance in ["visible"]:
        memory["appearance"] = memory["visible_appearance"]
    elif current_appearance and current_appearance in ["previous"]:
        memory["appearance"] = memory["previous_appearance"]
    
    return memory["appearance"]
        

def handle_on_message(message):
    time_now = datetime.now().strftime("%H:%M:%S")
    message = message.split(":")
    conversation = {"Time": time_now, "Name": message[1], "text": message[2]}
    prev_conversation = memory.get("conversation", [])
    new_conversation = prev_conversation + [conversation]
    if len(new_conversation) > 10:
        new_conversation = new_conversation[-10:]
    memory["conversation"] = new_conversation
    tailoring_response = generate(json.dumps(conversation), tailoring_system_prompt)
    appearance, size, gender, persona, knowledge = tailoring_data_format(
        tailoring_response
    )
    
    memory["appearance"] = appearance_visibility(appearance)
        
    if size and size in ["bigger", "smaller", "normal"]:
        memory["size"] = size_updater(memory["size"], size)
    if gender and gender in ["male", "female"]:
        memory["gender"] = gender
    if persona:
        memory["persona"] = persona
        client = OpenAI(api_key=API_KEY)

        urls = suggest_urls_for_persona(client, persona, num_urls=10)
        print("Suggested URLs:")
        for url in urls:
            print(url)

        executor.submit(
            crawl_and_save_to_rag,
            start_urls=urls,
            openai_api_key=API_KEY,
            max_depth=0,
            max_pages=5,
        )


def on_message(ws, message):
    logger.info(f"Received message: {message}")
    handle_on_message(message)


ws_text = WebSocketApp(
    "{}/text/{}".format(ws_url, client_id),
    on_message=on_message,
)


def run_ws_text():
    ws_text.run_forever()


ws_text_thread = threading.Thread(target=run_ws_text)
ws_text_thread.daemon = True
ws_text_thread.start()


@app.get("/")
async def get():
    return "OK from sensing engine"


class ChangeExperimentRequest(BaseModel):
    TrialInfo: str


@app.post("/experiment/trial")
async def change_experiment_trial(change_experiment_request: ChangeExperimentRequest):
    trial_info = change_experiment_request.TrialInfo.split(",")
    experiment_controller.change_experiment(
        participant_id=trial_info[0],
        trial_id=trial_info[1],
        topic=trial_info[2],
        session_id=trial_info[3],
        emotion=trial_info[4],
    )
    return {
        "participantID": experiment_controller.participant_id,
        "trialID": experiment_controller.trial_id,
        "topic": experiment_controller.topic,
        "sessionID": experiment_controller.session_id,
        "emotion": experiment_controller.emotion,
    }


class ChangeExperimentStateRequest(BaseModel):
    Marker: str



class Context(BaseModel):
    content: str


@app.post("/experiment/context")
async def update_context(context: Context):
    memory["context"] = context.content
    return "Knowledge updated successfully"


@app.post("/experiment/state")
async def change_experiment_state(
    change_experiment_state_request: ChangeExperimentStateRequest,
):
    if change_experiment_state_request.Marker == "start trial":
        reset_app()
        experiment_controller.change_state("running")
        memory["session_start_time"] = datetime.now().strftime("%H:%M:%S")
    elif change_experiment_state_request.Marker == "trial ends":
        reset_app()
        experiment_controller.change_state("paused")
    return {
        "state": experiment_controller.state,
    }

# Add a storage for transcription results
transcription_results = {}

# Dictionary to store transcriptions with filename as key
transcription_storage = {}

# Log directory and CSV file path
LOG_DIR = "./log/transcription"
CSV_LOG_FILE = os.path.join(LOG_DIR, "transcription_logs.csv")

LOG_DIR_SPEECH = "./log"
CSV_LOG_FILE_SPEECH = os.path.join(LOG_DIR, "data_log.csv")


def initialize_csv_log():
    """Initialize CSV log file with headers if it doesn't exist"""
    # Create log directory if it doesn't exist
    os.makedirs(LOG_DIR, exist_ok=True)
    
    if not os.path.exists(CSV_LOG_FILE):
        with open(CSV_LOG_FILE, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(['timestamp', 'filename', 'file_path', 'status', 'text', 'error'])
            
            

def log_to_csv(filename: str, file_path: str, status: str, text: str = "", error: str = ""):
    """Log transcription result to CSV file"""
    initialize_csv_log()
    timestamp = datetime.now().isoformat()
    
    with open(CSV_LOG_FILE, 'a', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([timestamp, filename, file_path, status, text, error])


def process_user_list_from_json(json_file):
    with open(json_file, "r") as f:
        json_data = json.load(f)
        name_list = {item["Name"] for item in json_data if item.get("Name") != "Agent"}
        name_list = list(name_list)
        memory["users_in_vr"] = name_list
        # print("Names of people in the VR system.")
        # print(name_list)
        return name_list


@app.post("/data")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...), 
    file_size: int = Depends(valid_content_length)
):
    allowed_image_extensions = ["jpg", "png"]
    allowed_audio_extensions = ["wav", "m4a", "mp3"]
    allowed_text_extensions = ["json"]

    real_file_size = 0
    temp: IO = NamedTemporaryFile(delete=False)
    for chunk in file.file:
        real_file_size += len(chunk)
        if real_file_size > file_size:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Too large",
            )
        temp.write(chunk)
    temp.close()


    file_extension = file.filename.split(".")[-1].lower()

    if file_extension in allowed_image_extensions:
        image_path = "./data/images/{}".format(file.filename)
        shutil.move(temp.name, image_path)
        queue["image"].append(image_path)
        
    elif file_extension in allowed_audio_extensions:
        speech_path = "./data/audio/{}".format(file.filename)
        shutil.move(temp.name, speech_path)
        queue["audio"].append(speech_path)
        
        
        memory["audio_timer"] = memory["audio_timer"] + 3
        audio_timer = memory["audio_timer"]
        log_timestamp(f"🔀 Reasoning window = {audio_timer} seconds", logging.DEBUG)
        
        memory["current_user"] = Path(file.filename).stem.split("_")[0]
        
        # Initialize the job status using filename as key
        transcription_results[file.filename] = {
            "status": "processing",
            "file_path": speech_path,
            "filename": file.filename
        }
        
        try:
            memory["audio_filename"].append(file.filename)
            # memory["audio_filename"] = file.filename
            
            log_timestamp(f"🎯✅ Audio Filename {file.filename}", logging.INFO)
            speech, sr = librosa.load(speech_path)
            text = transcribe(
                speech, sr, ml_models["asr_model"], ml_models["asr_processor"]
            )
            text = str(text)
                # Store the result with filename as job_id
            transcription_results[file.filename] = {
                "status": "completed",
                "text": text,
                "file_path": speech_path,
                "filename": file.filename
            }
            
            # Log to CSV
            log_to_csv(file.filename, speech_path, "completed", text)
            

            # cleaned_text = remove_special_characters(text)
            
            return {"text": f"{text.strip(' ,[]}{')}"}
        
        except Exception as e:
            error_msg = str(e)
            transcription_results[file.filename] = {
                "status": "error",
                "error": error_msg,
                "file_path": file.filename,
                "filename": speech_path
            }
            
            # Log error to CSV
            log_to_csv(file.filename, speech_path, "error", "", error_msg)
            
            return {"text": f"Transcription Failed! Please say it again."}
        
        
    elif file_extension in allowed_text_extensions:
        text_path = "./data/json/{}".format(file.filename)
        shutil.move(temp.name, text_path)
        queue["json"].append(text_path)
        # Add finding the list of users task to background tasks
        background_tasks.add_task(process_user_list_from_json, text_path)
        
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported file type"
        )
        
    return {"message": "File uploaded successfully!"}



def send_ws_audio(path):
    if path != "":
        ws = create_connection(
            "{}/audio/{}".format(ws_url, client_id), sslopt={"cert_reqs": ssl.CERT_NONE}
        )
        ws.send(path)
        result = ws.recv()
        ws.close()


def send_ws_json(json):
    ws = create_connection(
        "{}/json/{}".format(ws_url, client_id), sslopt={"cert_reqs": ssl.CERT_NONE}
    )
    ws.send(json)
    result = ws.recv()
    ws.close()
    

def send_ws_audio_and_json(combined_data_path):
    
    if combined_data_path != "":
        ws1 = create_connection(
            "{}/combined/{}".format(ws_url, client_id), sslopt={"cert_reqs": ssl.CERT_NONE}
        )
        
        ws1.send(combined_data_path)
        result = ws1.recv()
        ws1.close() 
    
    

import  uuid    

def speech_process_script():
    with thread_semaphore:
        memory["status"] = "busy"

        # only change the voice if the memory["gender"] is male or female. Otherwise keep the previous voice
        if memory["gender"] == "male" or "female":
            memory["voice"] = memory["gender"]

        try:
            
            if memory["voice_style"] == "":
                memory["voice_style"] = "Friendly"
            
            context = f"""
                your gender: {memory["gender"]},
                your appearance: {memory["appearance"]},
                your size: {memory["size"]},
                environment context: {memory["context"]},
            """
            
            talk_input = f"""
                current_user: {memory["current_user"]},
                users_in_vr: {memory["users_in_vr"]},
                number_of_users: {len(memory["users_in_vr"])},
                discussion_topic: {experiment_controller.topic},
                role: {memory["role"]},
                script: {memory["script"]},
                persona: {memory["persona"]},
                conversation: {memory["conversation"]},
                scene_description: {memory["scene_des"]},
                speaker: {voice_map[memory["voice"]]},
                context: {context}
            """
        
            if experiment_controller.knowledge:
                talk_response = generate_response_rag(
                    talk_input,
                    script_prompt,
                )
            else:
                talk_response = generate(
                    talk_input,
                    script_prompt,
                )
            response, style = talk_data_format(talk_response)
            print("talk data generated")
            log_timestamp(f"✅ Speech process finished until generating speech response", logging.DEBUG)
            time_now = datetime.now().strftime("%H:%M:%S")
            conversation = {"Time": time_now, "Name": "Agent", "text": response}
            
            audio_file_name = memory["audio_filename"]
            log_timestamp(f"✅ audio_file name =  {audio_file_name}", logging.DEBUG)

            prev_conversation = memory["conversation"]
            new_conversation = prev_conversation + [conversation]
            if len(new_conversation) > 5:
                new_conversation = new_conversation[-5:]
            memory["conversation"] = new_conversation
            # generated_ssml = ssml_formatter(voice_map[memory["voice"]], style, response) # change this back for the generated style of talking
            generated_ssml = ssml_formatter(voice_map[memory["voice"]], memory["voice_style"], response)
            
            print(f"generated SSML = {generated_ssml}")
            log_timestamp(f"Generated SSML = {generated_ssml}", logging.DEBUG)
            last_audio_filename = str(memory["audio_filename"][-1])
            last_audio_filename = os.path.splitext(last_audio_filename)[0]
            
            log_timestamp(f"✅ audio_file name exists", logging.DEBUG)
            
            unique_id = str(uuid.uuid4())


            generated_audio_file, audio_length = generate_speech(generated_ssml, last_audio_filename)
            
            log_timestamp(f"✅ Speech process finished generating azure ssml", logging.DEBUG)
            
            print("ssml audio generated")
            memory["last_message_length"] = audio_length

            data_log = [
                {
                    "talk_input": talk_input,
                    "script_prompt": script_prompt,
                    "talk_response": talk_response,
                    "Time": time_now,
                    "Conversation": str(memory["conversation"]),
                    "Scene_Description": memory["scene_des"],
                    "Object_Location": str(memory["object_location"]),
                    "Response": response,
                    "Style": style,
                    "Response_Audio": generated_audio_file,
                    "processed_audio_files": str(memory["processed_audio_files"]),
                }
            ]
            log_data_to_csv(data_log, "./log/speech_data_log_SCRIPT.csv")

            memory["status"] = "ready"
            return response, generated_audio_file
        except Exception as e:
            logger.error(f"Error in speech process: {e}")
            log_timestamp(f"Speech generation failed! Here's the reason!  {e}", logging.DEBUG)
            memory["status"] = "ready"

            return "", ""

def speech_process():
    with thread_semaphore:
        memory["status"] = "busy"

        # only change the voice if the memory["gender"] is male or female. Otherwise keep the previous voice
        if memory["gender"] == "male" or "female":
            memory["voice"] = memory["gender"]

        try:
            persona = """
                User Prompt: {}

                Agent Big Five Persona: {}
            """.format(
                memory["persona"], memory["agent_big_five_persona"]
            )

            context = """
                your gender: {},
                your appearance: {},
                your size: {},
                evironment context: {},
            """.format(
                memory["gender"],
                memory["appearance"],
                memory["size"],
                memory["context"],
            )
            
            if memory["role"] == "":
                memory["role"] = "Friendly agent"
            
            
            talk_input = f"""
                current_user: {memory["current_user"]},
                users_in_vr: {memory["users_in_vr"]},
                number_of_users: {len(memory["users_in_vr"])},
                discussion_topic: {experiment_controller.topic},
                role: {memory["role"]},
                conversation: {memory["conversation"]},
                scene_description: {memory["scene_des"]},
                persona: {persona},
                speaker: {voice_map[memory["voice"]]},
                context: {context}
            """
        
            if experiment_controller.knowledge:
                talk_response = generate_response_rag(
                    talk_input,
                    talk_system_prompt,
                )
            else:
                talk_response = generate(
                    talk_input,
                    talk_system_prompt,
                )
            response, style = talk_data_format(talk_response)
            print("talk data generated")
            log_timestamp(f"✅ Speech process finished until generating speech response", logging.DEBUG)
            time_now = datetime.now().strftime("%H:%M:%S")
            conversation = {"Time": time_now, "Name": "Agent", "text": response}
            
            audio_file_name = memory["audio_filename"]
            log_timestamp(f"✅ audio_file name =  {audio_file_name}", logging.DEBUG)

            prev_conversation = memory["conversation"]
            new_conversation = prev_conversation + [conversation]
            if len(new_conversation) > 5:
                new_conversation = new_conversation[-5:]
            memory["conversation"] = new_conversation
            generated_ssml = ssml_formatter(voice_map[memory["voice"]], style, response)
            
            
            print(f"generated SSML = {generated_ssml}")
            log_timestamp(f"Generated SSML = {generated_ssml}", logging.DEBUG)
            
            last_audio_filename = str(memory["audio_filename"][-1])
            last_audio_filename = os.path.splitext(last_audio_filename)[0]
            
            log_timestamp(f"✅ audio_file name exists", logging.DEBUG)

            generated_audio_file, audio_length = generate_speech(generated_ssml, last_audio_filename)
            
            log_timestamp(f"✅ Speech process finished generating azure ssml", logging.DEBUG)
            
            print("ssml audio generated")
            memory["last_message_length"] = audio_length

            data_log = [
                {
                    "talk_input": talk_input,
                    "talk_system_prompt": talk_system_prompt,
                    "talk_response": talk_response,
                    "Time": time_now,
                    "Conversation": str(memory["conversation"]),
                    "Scene_Description": memory["scene_des"],
                    "Object_Location": str(memory["object_location"]),
                    "Persona": persona,
                    "Response": response,
                    "Style": style,
                    "Response_Audio": generated_audio_file,
                    "processed_audio_files": str(memory["processed_audio_files"]),
                }
            ]
            log_data_to_csv(data_log, "./log/speech_data_log.csv")

            memory["status"] = "ready"
            return response, generated_audio_file
        except Exception as e:
            logger.error(f"Error in speech process: {e}")
            log_timestamp(f"Error in speech process: {e}", logging.DEBUG)
            memory["status"] = "ready"
            default_response, generated_audio_file = speech_process_default(
                "I am sorry, I didn't quite catch that. Please say it again."
            )
            return default_response, generated_audio_file

def speech_process_default(default_response):
    time_now = datetime.now().strftime("%H:%M:%S")
    prev_conversation = memory["conversation"]
    conversation = {"Time": time_now, "Name": "Agent", "text": default_response}
    new_conversation = prev_conversation + [conversation]
    if len(new_conversation) > 10:
        new_conversation = new_conversation[-10:]
    memory["conversation"] = new_conversation
    generated_ssml = ssml_formatter(
        voice_map[memory["voice"]], "neutral", default_response
    )
    last_audio_filename = str(memory["audio_filename"][-1])
    last_audio_filename = os.path.splitext(last_audio_filename)[0]

    generated_audio_file, audio_length = generate_speech(generated_ssml, last_audio_filename)
    memory["last_message_length"] = audio_length
    
    return default_response, generated_audio_file
    # send_ws_audio(generated_audio_file)


def actions_process():
    with thread_semaphore:
        action_input = f"""
            current_user: {memory["current_user"]},
            users_in_vr: {memory["users_in_vr"]},
            number_of_users: {len(memory["users_in_vr"])},
            object_location: {memory["object_location"]},
            personality: { memory["persona"]},
            conversation: {memory["conversation"]},
        """

        response = generate(action_input, action_system_prompt)
        follow, rotation, position, animation, facial_animation = action_data_format(response)

        try:
            movementPath = [
                {"actionType": "rotate", "data": rotation},
                {"actionType": "move", "data": position},
            ]
            script = "public void Execute() { Debug.Log('Hello World'); }"
            # resize = {"x": 1.5, "y": 1.5, "z": 1.5}

            send_data = {
                "follow": follow,
                "movementPath": movementPath,
                "script": script,
                "resize": memory["size"],
                "changeAgent": memory["appearance"],
                "animation": animation,
                "facial_animation": facial_animation,
            }
        except:
            send_data = {
                "follow": "",
                "movementPath": [],
                "script": "",
                "resize": {},
                "changeAgent": "",
                "animation": "",
                "facial_animation": "",
            }
        time_now = datetime.now().strftime("%H:%M:%S")
        data_log = [
            {
                "action_input": action_input,
                "action_system_prompt": action_system_prompt,
                "response": response,
                "Time": time_now,
                "send_data":send_data,
            }
        ]
        
        log_data_to_csv(data_log, "./log/action_data_log.csv")
        logger.info(f"Action: {send_data}")
        # send_ws_json(json.dumps(send_data))
        return send_data
        
        
def tailoring_process(urls):
    crawl_and_save_to_rag(
        start_urls=urls, openai_api_key=API_KEY, max_depth=0, max_pages=5
    )
    speech_process_default(
        "I have updated my knowledge according to your demand. Now I am ready to assist you."
    )
    memory["status"] = "ready"


# do we even need this?
@repeat_every(seconds=30)
async def process_images():
    # if experiment_controller.state != "running":
    #     return
    if len(queue["image"]) > 0:
        image_path = queue["image"][0]
        system_prompt = image_describe_system_prompt()
        response = describe_images(image_path, system_prompt)
        memory["scene_des"] = response
        queue["image"].clear()
    return

@app.post("/script_selector")
async def update_context(context: Context):
    memory["script_selector"] = context.content
    
    print(f"Current script = ")
    print(memory["script_selector"])
    return "Script updated successfully."

@app.post("/agent_condition")
async def update_context(context: Context):
    memory["agent_condition"] = context.content
    
    print(f"Current agent condition = ")
    print(memory["agent_condition"])
    return "Agent condition changed successfully."
    
    
def send_agent_action_to_vr_system(agent_condition, agent_action):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = f"./output/action_json/agent_update_{agent_condition}_{timestamp}.json"
    
    
    with open(json_path, "w") as f:
        json.dump(agent_action, f, indent=4) 
    combined_file_path = send_combined(json_path, "")
    send_ws_audio_and_json(combined_file_path)
        
    print(f"Agent Updated to {agent_condition}")
    log_timestamp(f"⏰ Agent Updated to {agent_condition}", logging.INFO)


def update_agent_according_to_memory_condition():

    agent_condition = memory["agent_condition"]

    print(f"Updating agent = {agent_condition} ")
    os.makedirs("./output/action_json/", exist_ok=True)
    
    if agent_condition == "giant_humanoid":
        memory["role"] = "A giant humanoid moderator with a booming voice, and intimidating appearance"
        
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.5, "y": 1.5, "z": 1.5}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
    
    elif agent_condition == "teddy_bear":
        
        memory["role"] = "A cute, small teddy bear moderator that is friendly and cheerful."
        memory["appearance"] = appearance_visibility("teddy_bear")
        memory["size"] = {"x": 0.5, "y": 0.5, "z": 0.5}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "invisible":
        memory["appearance"] = appearance_visibility("invisible")
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "ball":
        memory["appearance"] = appearance_visibility("ball")
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "abstract":
            memory["appearance"] = appearance_visibility("abstract")
            memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
            agent_action = build_action_json_based_on_agent_condition( 
                change_agent= memory["appearance"], 
                resize = memory["size"], 
            )
            send_agent_action_to_vr_system(agent_condition, agent_action)
        
        
    elif agent_condition == "normal":
        
        memory["role"] = "A friendly moderator helping the users in social VR."
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "agent_true":
        memory["agent_turn"] = True
    elif agent_condition == "agent_false":
        memory["agent_turn"] = False
        
    elif agent_condition == "cop":
        
        memory["role"] = "A stern police officer moderator who reprimends everyone."
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "referee":
        
        memory["role"] = "A referee moderator who finds fault with both parties"
        
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "friend":
        
        memory["role"] = "A friendly moderator who tries to diffuse the situation no matter the cost. Sometimes even downplaying the harrassment situation"
        
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "public":
        
        memory["role"] = "A moderator who publicly call out to everyone that there is harassment going on. And one person is harrassing the other."
        
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "distract":
        
        memory["role"] = "A moderator who tries to distract the harasser quietly without making a scene."
        
        memory["appearance"] = appearance_visibility(memory["gender"])
        memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
        agent_action = build_action_json_based_on_agent_condition( 
            change_agent= memory["appearance"], 
            resize = memory["size"], 
        )
        send_agent_action_to_vr_system(agent_condition, agent_action)
        
    elif agent_condition == "defence":
                
            memory["role"] = "A moderator who tries to defend the victim by going in between the harasser and the victim or by following the harasser."
            
            memory["appearance"] = appearance_visibility(memory["gender"])
            memory["size"] = {"x": 1.01, "y": 1.01, "z": 1.01}
            agent_action = build_action_json_based_on_agent_condition( 
                change_agent= memory["appearance"], 
                resize = memory["size"], 
            )
            send_agent_action_to_vr_system(agent_condition, agent_action)
        
    else:
        
        print("No matching condition. Agent role not updated.")
        log_timestamp(f"No matching condition! Agent role not updated!", logging.INFO)
        pass
    
    memory["audio_filename"] = []
    memory["json_filename"] = []
    return None
    
    
def reasoning_action():
    if memory["voice_style"] == "":
        memory["voice_style"] = "Friendly"
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    context = f"""
        your gender: {memory["gender"]},
        your appearance: {memory["appearance"]},
        your size: {memory["size"]},
        evironment context: {memory["context"]},
    """
    
    
    memory["script"] = scenebuilder("basic") 
    
    reasoning_input = f"""
        time_now: {timestamp}
        current_user: {memory["current_user"]},
        users_in_vr: {memory["users_in_vr"]},
        number_of_users: {len(memory["users_in_vr"])},
        conversation: {memory["conversation"]},
        role: {memory["role"]},
        script: {memory["script"]},
        context: {context}
    """

    log_timestamp(f"reasoning input\n {reasoning_input}\n", logging.INFO)
    
    should_speak = False
    
    speak_resonpse = generate(
            reasoning_input,
            conversation_follower_better_system_prompt,  
    )
    
    should_speak = conversation_follower_data_format(speak_resonpse)
    
    print(f"speak_resonpse step = {speak_resonpse}")
    log_timestamp(f"speak_resonpse step = {speak_resonpse}", logging.INFO)
    
    
    if should_speak == "false" or should_speak == False:
        memory["agent_turn"] = False
    else:
        memory["agent_turn"] = True
    
    print(f"Reasoning step = {should_speak}")
    log_timestamp(f"Reasoning step = {should_speak}", logging.INFO)
    

@repeat_every(seconds=4)
async def reasoning():
    """
    Main reasoning function that runs speech and action processes in parallel,
    waits for both to complete, and combines their results.
    """
    
        
    if memory["audio_timer"] <= 0:
      
        log_timestamp("✅ No Audio received recently! Quiting Reasoning!", logging.INFO)
        return None
        
    start_time = datetime.now()
    
    log_timestamp("🚀 REASONING STARTED", logging.INFO)
    
    log_timestamp("✅ Memory status is ready, checking conditions", logging.INFO)
    should_run_threads = False
    
    if memory["agent_condition"] != "":
        update_agent_according_to_memory_condition()
        memory["agent_condition"] = ""
        return None
    
    agents_turn = memory["agent_turn"]
    
    log_timestamp(f"📝 Is it Agent's turn? {agents_turn}", logging.DEBUG)
    if memory["agent_turn"] == False:
        reasoning_action()
    
    log_timestamp(f"📝 Is it Agent's turn after reasoning? {agents_turn}", logging.DEBUG)
    if memory["agent_turn"] == False:
        log_timestamp(f"📝 Breaking from reasoning function Because agent's turn is {agents_turn}", logging.DEBUG)
        return None
    
    memory["audio_timer"] = memory["audio_timer"] + 5
    
    log_timestamp(f"📝 Is it Agent's turn after quiting? {agents_turn}", logging.DEBUG)
    
    should_run_threads = memory["agent_turn"]
    
    # Check if system is ready
    if memory["status"] != "ready":
        log_timestamp(f"❌ Memory status not ready (status: {memory['status']}), skipping reasoning", logging.WARNING)
        return None
        
    # Check conditions to determine if threads should run
    if len(memory["conversation"]) > 0:
        last_message = memory["conversation"][-1]
        log_timestamp(f"📝 Found {len(memory['conversation'])} messages in conversation", logging.DEBUG)
        
        if last_message["Name"] != "Agent":
            should_run_threads = True
            log_timestamp(f"✅ Last message from '{last_message['Name']}' (not Agent), will run threads", logging.INFO)
        else:
            last_message_time = last_message["Time"]
            last_message_time = datetime.strptime(last_message_time, "%H:%M:%S")
            now = datetime.now()
            last_message_time = last_message_time.replace(
                year=now.year, month=now.month, day=now.day
            )
            time_diff = (now - last_message_time).total_seconds() - memory["last_message_length"]
            
            log_timestamp(f"⏰ Time difference: {time_diff:.2f}s (threshold: 30s)", logging.DEBUG)
            
            if time_diff > 30:  # change this to make it run proactively
                should_run_threads = True
                log_timestamp(f"✅ Time difference {time_diff:.2f}s > 30s, will run threads", logging.INFO)
            else:
                log_timestamp(f"⏸️ Time difference {time_diff:.2f}s <= 30s, threads not needed", logging.INFO)
    else:
        log_timestamp("📝 No messages in conversation, checking session start time", logging.DEBUG)
        
        if memory["session_start_time"] != "":
            now = datetime.now()
            session_start_time = datetime.strptime(
                memory["session_start_time"], "%H:%M:%S"
            )
            session_start_time = session_start_time.replace(
                year=now.year, month=now.month, day=now.day
            )
            time_diff = (now - session_start_time).total_seconds() - memory["last_message_length"]
            
            log_timestamp(f"⏰ Session time difference: {time_diff:.2f}s (threshold: 30s)", logging.DEBUG)
            
            if time_diff > 30:
                should_run_threads = True
                log_timestamp(f"✅ Session time difference {time_diff:.2f}s > 30s, will run threads", logging.INFO)
            else:
                log_timestamp(f"⏸️ Session time difference {time_diff:.2f}s <= 30s, threads not needed", logging.INFO)
        else:
            log_timestamp("⚠️ No session start time available", logging.WARNING)
    
    if should_run_threads:
        log_timestamp("🔄 CONDITIONS MET - Starting parallel execution of speech and action processes", logging.INFO)
        
        try:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="reasoning") as executor:
                # Log thread pool creation
                log_timestamp("🏗️ ThreadPoolExecutor created with 2 workers", logging.DEBUG)
                
                # Submit both tasks to the thread pool
                submit_time = datetime.now()
                log_timestamp("📤 Submitting actions_process to thread pool", logging.DEBUG)
                action_future = executor.submit(actions_process_safe)
                
                log_timestamp("📤 Submitting speech_process to thread pool", logging.DEBUG)
                speech_future = executor.submit(speech_process_safe)
                
                submit_duration = (datetime.now() - submit_time).total_seconds() * 1000
                log_timestamp(f"⚡ Both tasks submitted in {submit_duration:.2f}ms", logging.DEBUG)
                
                # Wait for both tasks to complete and collect results
                log_timestamp("⏳ Waiting for both processes to complete...", logging.INFO)
                
                speech_wait_start = datetime.now()
                log_timestamp("🎤 Waiting for speech process to complete...", logging.INFO)
                
                action_wait_start = datetime.now()
                log_timestamp("🎯 Waiting for action process to complete...", logging.INFO)
                action_result = action_future.result(timeout=120)  # 120 second timeout
                action_duration = (datetime.now() - action_wait_start).total_seconds()
                log_timestamp(f"✅ 🎯 ACTION PROCESS COMPLETED in {action_duration:.3f}s", logging.INFO)
                
                speech_response, speech_result = speech_future.result(timeout=120)  # 120 second timeout
                
                
                if speech_response == "error" and len(memory["audio_filename"]) != 0:
                    print("Sending only json!")
                    
                    action_result["audio_filename"] = ""
                    
                    follow = action_result.pop("follow") 
                    action_result["follow"] = follow 
                    
                    os.makedirs("./output/action_json/", exist_ok=True)
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    
                    json_path = f"./output/action_json/{timestamp}.json"
                    with open(json_path, "w") as f:
                        json.dump(action_result, f, indent=4) 
                        
                    memory["audio_filename"] = []
                    memory["json_filename"] = []
                    
                    combined_file_path = send_combined(json_path, "")
                    send_ws_audio_and_json(combined_file_path)
                
                    # send_ws_json(json.dumps(action_result))
                    log_timestamp(f"⏰ ❌ Error! AUDIO GENERATION FAILED! Only sending Json: {speech_response}", logging.INFO)
                    
                    
                    memory["agent_turn"] = False # Need to think about this logic
                    return None
                
                else: 
                    print("Sending both json and json!")
                    speech_duration = (datetime.now() - speech_wait_start).total_seconds()
                    log_timestamp(f"✅ 🎤 SPEECH PROCESS COMPLETED in {speech_duration:.3f}s", logging.INFO)
                    
                    both_completed_time = datetime.now()
                    total_processing_time = (both_completed_time - submit_time).total_seconds()
                    log_timestamp(f"🎉 BOTH PROCESSES COMPLETED - Total processing time: {total_processing_time:.3f}s", logging.INFO)
                    
                    # Combine the results
                    combine_start = datetime.now()
                    log_timestamp("🔀 Starting result combination", logging.DEBUG)
                    

                    combined_result = combine_results(speech_result, action_result)
                    combine_duration = (datetime.now() - combine_start).total_seconds() * 1000
                    log_timestamp(f"✅ Results combined in {combine_duration:.2f}ms", logging.DEBUG)
                    
                    # sending files
                    send_time_start = datetime.now()
                    
                    log_timestamp("🔀 Starting sending audio and json", logging.DEBUG)
                    
                    audio_filenames =  str(memory["audio_filename"])
                    json_filenames =  str(memory["json_filename"])
                    
                    
                    # adding extra fields to action results requested by Imtiaz
                    audio_response_filename = os.path.basename(speech_result)
                    action_result["audio_filename"] = os.path.basename(audio_response_filename) 
                    
                    follow = action_result.pop("follow") 
                    action_result["follow"] = follow 
                    
                    os.makedirs("./output/action_json/", exist_ok=True)
                    
                    json_path = "./output/action_json/" + Path(audio_response_filename).stem + ".json"
                    with open(json_path, "w") as f:
                        json.dump(action_result, f, indent=4) 
                    
                    
                    combined_file_path = send_combined(json_path, speech_result)
                    send_ws_audio_and_json(combined_file_path)

                    # send_ws_json(json.dumps(action_result))
                    # send_ws_audio(speech_result)
                        
                    sending_duration = (datetime.now() - send_time_start).total_seconds() * 1000
                    
                    log_timestamp(f"✅ Audio and Json send in {sending_duration:.2f}ms", logging.DEBUG)
                    
                    # Final result ready
                    total_duration = (datetime.now() - start_time).total_seconds()
                    log_timestamp(f"🚀 ✅ COMBINED RESULT READY TO SEND - Total execution time: {total_duration:.3f}s", logging.INFO)
                    time_now = datetime.now().strftime("%H:%M:%S")
                    data_log = [
                        {
                            "Time": time_now,
                            "audio_filenames": audio_filenames,
                            "json_filenames":  json_filenames,
                            "Conversation": str(memory["conversation"]),
                            "Object_Location": str(memory["object_location"]),
                            "action_result": action_result,
                            "speech_response": speech_response,
                            "Scene_Description": memory["scene_des"],
                            "Response_filename": speech_result,
                        }
                    ]
                    memory["audio_filename"] = []
                    memory["json_filename"] = []
                    
                    log_data_to_csv(data_log, "./log/combined_data_log.csv")
                    log_data_to_csv(combined_result, "./log/combined_results.csv")
                    
                    
                    memory["agent_turn"] = False # Need to think about this logic
                    return combined_result
                
                
        except TimeoutError as e:
            error_time = datetime.now()
            total_time = (error_time - start_time).total_seconds()
            log_timestamp(f"⏰ ❌ TIMEOUT ERROR after {total_time:.3f}s: {str(e)}", logging.ERROR)
            return None
        except Exception as e:
            error_time = datetime.now()
            total_time = (error_time - start_time).total_seconds()
            log_timestamp(f"💥 ❌ EXECUTION ERROR after {total_time:.3f}s: {str(e)}", logging.ERROR)
            return None
    
    end_time = datetime.now()
    total_time = (end_time - start_time).total_seconds()
    log_timestamp(f"⏸️ CONDITIONS NOT MET - No threads started. Total time: {total_time:.3f}s", logging.INFO)
    return None

def speech_process_safe():
    """
    Safe wrapper for speech_process with error handling and detailed logging
    """
    thread_name = threading.current_thread().name
    start_time = datetime.now()
    
    log_timestamp(f"🎤 [{thread_name}] SPEECH PROCESS STARTED", logging.INFO)
    
    try:
        result = speech_process() 
        # result = speech_process_script() 
        
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        log_timestamp(f"🎤 ✅ [{thread_name}] SPEECH PROCESS FINISHED SUCCESSFULLY in {duration:.3f}s", logging.INFO)
        log_timestamp(f"🎤 📊 [{thread_name}] Speech result preview: {str(result)[:100]}{'...' if len(str(result)) > 100 else ''}", logging.DEBUG)
        
        return result
        
    except Exception as e:
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        print("Speech generation FAILED!")
        
        log_timestamp(f"🎤 ❌ [{thread_name}] SPEECH PROCESS FAILED after {duration:.3f}s: {str(e)}", logging.ERROR)
        return "error", ""
        # return {"error": "error", "duration": duration}
        # return "error"

def actions_process_safe():
    """
    Safe wrapper for actions_process with error handling and detailed logging
    """
    thread_name = threading.current_thread().name
    start_time = datetime.now()
    
    log_timestamp(f"🎯 [{thread_name}] ACTION PROCESS STARTED", logging.INFO)
    
    try:
        result = actions_process() 
        
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        log_timestamp(f"🎯 ✅ [{thread_name}] ACTION PROCESS FINISHED SUCCESSFULLY in {duration:.3f}s", logging.INFO)
        log_timestamp(f"🎯 📊 [{thread_name}] Action result preview: {str(result)[:100]}{'...' if len(str(result)) > 100 else ''}", logging.DEBUG)
        
        return result
        
    except Exception as e:
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        log_timestamp(f"🎯 ❌ [{thread_name}] ACTION PROCESS FAILED after {duration:.3f}s: {str(e)}", logging.ERROR)
        send_data = {
                "follow": "",
                "movementPath": [],
                "script": "",
                "resize": {},
                "changeAgent": "",
                "animation": "",
                "facial_animation": "",
            }
        return send_data

def combine_results(speech_result, action_result):
    """
    Combine results from speech and action processes with detailed logging.
    """
    combine_start = datetime.now()
    log_timestamp("🔀 Starting detailed result combination", logging.DEBUG)
    
    combined = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
        "speech_result": speech_result,
        "action_result": action_result,
        "combined_success": True,
        "processing_info": {
            "combination_time": combine_start.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        }
    }
    
    # Handle error cases
    speech_error = isinstance(speech_result, dict) and speech_result.get("success") is False
    action_error = isinstance(action_result, dict) and action_result.get("success") is False
    
    if speech_error or action_error:
        combined["combined_success"] = False
        combined["errors"] = []
        
        if speech_error:
            error_msg = f"Speech: {speech_result.get('error', 'Unknown error')}"
            combined["errors"].append(error_msg)
            log_timestamp(f"⚠️ Speech process had error: {error_msg}", logging.WARNING)
            
        if action_error:
            error_msg = f"Action: {action_result.get('error', 'Unknown error')}"
            combined["errors"].append(error_msg)
            log_timestamp(f"⚠️ Action process had error: {error_msg}", logging.WARNING)
    
    # Log result sizes
    speech_size = len(str(speech_result)) if speech_result else 0
    action_size = len(str(action_result)) if action_result else 0
    combined_size = len(str(combined))
    
    log_timestamp(f"📊 Result sizes - Speech: {speech_size} chars, Action: {action_size} chars, Combined: {combined_size} chars", logging.DEBUG)
    
    combine_end = datetime.now()
    combination_duration = (combine_end - combine_start).total_seconds() * 1000
    combined["processing_info"]["combination_duration_ms"] = combination_duration
    
    log_timestamp(f"✅ 🔀 RESULT COMBINATION COMPLETED in {combination_duration:.2f}ms - Success: {combined['combined_success']}", logging.INFO)
    
    return combined


    

@repeat_every(seconds=1)
async def check_queue():
    # if experiment_controller.state != "running":
    #     return
    if memory["audio_timer"] > 0:
        memory["audio_timer"] = memory["audio_timer"] - 1
        audio_timer = memory["audio_timer"]
        log_timestamp(f"🔀 Reasoning window = {audio_timer} seconds", logging.DEBUG)
        
    conversation = []
    json_data = json.dumps({})

    if len(queue["audio"]) > 0:
        for speech_path in queue["audio"]:
            try:
                file_name = speech_path.split("/")[-1]
                user_id = file_name.split("_")[0]
                speech, sr = librosa.load(speech_path)
                text = transcribe(
                    speech, sr, ml_models["asr_model"], ml_models["asr_processor"]
                )
                if experiment_controller.emotion == "True":
                    emotion = predict_emotion(
                        speech_path,
                        ml_models["emotion_model"],
                        ml_models["feature_extractor"],
                    )
                else:
                    emotion = "no emotion"
                time_now = datetime.now().strftime("%H:%M:%S")
                conversation.append(
                    {
                        "Time": time_now,
                        "Name": user_id,
                        "text": text,
                        "emotion": emotion,
                    }
                )
                prev_conversation = memory.get("conversation", [])
                new_conversation = prev_conversation + conversation
                if len(new_conversation) > 10:
                    new_conversation = new_conversation[-10:]
                memory["conversation"] = new_conversation
                memory["processed_audio_files"].append(speech_path)
            except Exception as e:
                logger.error(f"Error processing audio file {speech_path}: {e}")
        queue["audio"].clear()
        tailoring_response = generate(json.dumps(conversation), tailoring_system_prompt)
        appearance, size, gender, persona, knowledge = tailoring_data_format(
            tailoring_response
        )
        
        memory["appearance"] = appearance_visibility(appearance)
            
        if size and size in ["bigger", "smaller", "normal"]:
            memory["size"] = size_updater(memory["size"], size)
        if gender and gender in ["male", "female"]:
            memory["gender"] = gender
        if persona:
            memory["persona"] = persona

    if len(queue["json"]) > 0:
        try:
            with open(queue["json"][-1], "r") as f:
                json_data = json.load(f)
                memory["object_location"] = json.dumps(json_data)
                json_file_name = f.name.split("/")[-1]
                log_timestamp(f"🎯✅ Json Filename {json_file_name}", logging.INFO)
                if json_file_name.endswith("json"):
                    memory["json_filename"] = [json_file_name]
        except Exception as e:
            logger.error(f"Error processing JSON file {queue['json'][-1]}: {e}")
        queue["json"].clear()
    return


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)