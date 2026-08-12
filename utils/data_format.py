import json
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def tailoring_data_format(response):
    try:
        response = json.loads(response)
        gender = response.get("gender")
        appearance = response.get("appearance")
        size = response.get("size")
        if appearance not in ["male", "female", "abstract", "invisible", "teddy_bear", "visible", "previous"]:
            appearance = ""
        if size not in ["bigger", "smaller", "normal"]:
            size = ""
        if gender not in ["male", "female"]:
            gender = ""
        persona = response.get("persona")
        knowledge = response.get("knowledge")
        
        return appearance, size, gender, persona, knowledge
    except:
        return "", "", "", "", ""


def reasoning_data_format(response):
    try:
        response = json.loads(response)
        task = response.get("task")
        trigger_talk = response.get("trigger_talk")
        trigger_action = response.get("trigger_action")
        return task, trigger_talk, trigger_action
    except:
        return "", False, False


def talk_data_format(talk_response):
    try:
        talk_response = json.loads(talk_response)
        response = talk_response.get("response")
        style = talk_response.get("style")
        return response, style
    except:
        return "Sorry, there is an error. Can you repeat the question again?", "" 
    
def conversation_follower_data_format(talk_response):
    try:
        talk_response = json.loads(talk_response)
        response = talk_response.get("speak")
        return response
    except:
        return True


def action_data_format(response):
    try:
        response = json.loads(response)
        follow = response.get("follow")
        position = response.get("position")
        rotation = response.get("rotation")
        animation = response.get("animation")
        facial_animation = response.get("facial_animation")
        return follow, rotation, position, animation, facial_animation
    except:
        return "", {}, {}, "", ""


def get_answer_by_id(answers, question_id):
    return answers[question_id]["textAnswers"]["answers"][0]["value"]

