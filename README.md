# Designing Embodied AI Moderators for Social VR through Performative Enactments

> **Note:** This repository has been anonymized for double-blind review (ToCHI submission). Any identifying information (author names, institution, personal paths, API keys, etc.) has been removed or redacted.

## Overview

This is the **backend server-side application** for the paper *"Designing Embodied AI Moderators for Social VR through Performative Enactments."* It implements the core module that controls the VR embodied agent by communicating with the VR client over HTTPS/WebSocket.

We developed a backend server to support a modular system design that can be accessed remotely, while reducing the computational load on the VR agent by moving behavior generation and speech processing off the headset.

The server receives several types of data from the VR system:
- **Participant speech** (audio)
- **Visual scene data** (images)
- **Spatial information** (position and rotation of all avatars)

Participant speech is converted to text using the **Whisper-tiny** speech-to-text model, chosen for its balance of speed and accuracy, followed by an **emotion-recognition** step that tags each utterance with an affective label. The transcribed, tagged speech is stored in a conversation history along with the speaker's identity and a timestamp, allowing the agent to track who spoke, when, and in what emotional register. Scene images are interpreted by a **vision module** that produces a short description of the situation. This conversational, affective, visual, and spatial context is combined to construct tailored prompts that help the agent understand the current situation and respond appropriately.

## System Architecture

These prompts are passed to **LLM modules**, all implemented on **GPT-4-mini**, including the vision module, which produce the actionable outputs that guide the agent's behavior. To reduce latency and limit errors, the backend runs two modules in parallel:

- **Conversation module** — manages participant dialogue and relevant conversation history to generate the agent's verbal response and select a voice type, synthesized via **Azure Text-to-Speech** using a speech style matched to the affective context. The system also maintains a persistent memory of the agent's appearance, voice, gender, and other attributes so they remain consistent across commands. Prompts are constructed dynamically to include only the most relevant information, keeping the model focused on the latest context.

- **Action module** — receives a copy of the conversation data together with the spatial coordinates of all avatars in the scene, and determines where the agent should move and which animations to select for the current situation.

Running the speech and action modules concurrently reduces response time. Once both complete, the backend encoder combines the generated audio and text into a single custom data structure for transmission, avoiding synchronization issues in VR.

Finally, to support different instantiations of the agent, the backend holds a set of **design presets** that realize the four design dimensions described in the paper. Selecting a preset automatically loads its associated attributes — appearance, voice, animation, and size — enabling flexible yet consistent agent behavior.

## Requirements

- **OS:** Linux (Ubuntu 22.04 recommended), macOS, or Windows 11
- **Python:** 3.11 or higher
- **Framework:** Uvicorn / FastAPI
- **Client:** Unity VR Client (configured to stream to the backend host)
- ( `fastapi`, `openai`, `azure-cognitiveservices-speech`, `transformers`, etc. — see `requirements.txt`)

## How It Works / Setup & Quick Start

### Setup & Dependencies

##### Clone the repository and install dependencies

```bash
    pip install -r requirements.txt
```
The system runs as two separate services that must both be started:

1. **Start the WebSocket service** (handles real-time communication with the Unity/VR client):

```bash
   uvicorn main_ws:app_ws --host 0.0.0.0 --port 8080
```

2. **Start the main service** (handles core processing and waits for input from the Unity client):

```bash
   uvicorn main:app --host 0.0.0.0
```

Once both services are running, the backend is ready to receive speech, image, and spatial data from the Unity VR client and return the agent's synthesized behavior (speech + animation/movement instructions).

## Repository Structure
```diagram
├── main.py # Main FastAPI service
├── main_ws.py # WebSocket service for real-time VR client communication
├── requirements.txt # Python dependencies
└── ... # (add other relevant files/folders)
```
## Disclaimer

This code is provided for peer-review purposes as part of an anonymous submission. It may be incomplete relative to the final released version and is not intended for production use.