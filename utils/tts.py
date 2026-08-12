import logging
import os
import azure.cognitiveservices.speech as speechsdk
import time
from pydub import AudioSegment

from utils.data_log import log_timestamp

speech_key = "YOUR OWN AZURE SPEECH KEY"
service_region = "SERVICE REGION OF THE SPEECH KEY"

ssml_template = """
<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="en-US">
<voice name="{}">
<mstts:express-as style="{}" styledegree="2">
{}
</mstts:express-as>
</voice>
</speak>
"""


def get_audio_length_seconds(file_path):
    audio = AudioSegment.from_file(file_path,  format="wav")
    return len(audio) / 1000.0


def ssml_formatter(voice_name, style, text):
    return ssml_template.format(voice_name, style, text)


def generate_speech(input_ssml, last_audio_filename):
    speech_config = speechsdk.SpeechConfig(
        subscription=speech_key, region=service_region
    )
    speech_config.set_speech_synthesis_output_format(
        speechsdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm  # change this other format to get higher hrz audio outputs
    )
    ts = time.time()
    
    base = os.path.splitext(last_audio_filename)[0]
    file_name = "./output/response_{}.wav".format(base)
    audio_config = speechsdk.audio.AudioOutputConfig(filename=file_name)
    speech_synthesizer = speechsdk.SpeechSynthesizer(
        speech_config=speech_config, audio_config=audio_config
    )
    speech_synthesis_result = speech_synthesizer.speak_ssml_async(ssml=input_ssml).get()

    if (
        speech_synthesis_result.reason
        == speechsdk.ResultReason.SynthesizingAudioCompleted
    ):
        print("Speech synthesized for text")
        log_timestamp(f"✅ Azure sucess!", logging.DEBUG)
        audio_length = get_audio_length_seconds(file_name)
        return file_name, audio_length
    elif speech_synthesis_result.reason == speechsdk.ResultReason.Canceled:
        cancellation_details = speech_synthesis_result.cancellation_details
        print("Speech synthesis canceled: {}".format(cancellation_details.reason))
        log_timestamp(f"❌ Azure failed! Reason = {cancellation_details.reason}", logging.DEBUG)

        if cancellation_details.reason == speechsdk.CancellationReason.Error:
            if cancellation_details.error_details:
                print("Error details: {}".format(cancellation_details.error_details))
                log_timestamp(f"❌  Azure Error details = {cancellation_details.error_details}", logging.DEBUG)
                print("Did you set the speech resource key and region values?")
            # if os.path.exists(file_name):
            #     os.remove(file_name)
        return "", 0.0
