import librosa

G_SAMPLE_RATE = 16000

def resample(sample, samplerate):
    if samplerate != G_SAMPLE_RATE:
        data = librosa.resample(sample, orig_sr=samplerate, target_sr=G_SAMPLE_RATE)
        return data, G_SAMPLE_RATE
    return sample, samplerate

def load_sample(filename):
    y, sr = librosa.load(filename)
    return y, sr

def transcribe(sample, sr, model, processor):
    sample, sr = resample(sample, sr)
    model.config.forced_decoder_ids = None

    input_features = processor(sample, sampling_rate=sr, return_tensors="pt").input_features 
    
    # added line
    forced_ids = processor.get_decoder_prompt_ids(language="en", task="translate")
    predicted_ids = model.generate(input_features, forced_decoder_ids=forced_ids)

    # predicted_ids = model.generate(input_features)

    transcription = processor.batch_decode(predicted_ids, skip_special_tokens=True)
    return transcription