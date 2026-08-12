from typing import IO
from tempfile import NamedTemporaryFile
from fastapi import (
    FastAPI,
    File,
    Header,
    Depends,
    WebSocket,
    WebSocketDisconnect,
)
from starlette import status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from contextlib import asynccontextmanager
from websocket import create_connection
import wave
import json

origins = ["*"]

app_ws = FastAPI()

app_ws.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast_audio(self, audio_path):
        for connection in self.active_connections:
            with open(audio_path, "rb") as fd:
                contents = fd.read()
                await connection.send_bytes(contents)
                
    async def broadcast_combined(self, data_path):
       for connection in self.active_connections:
            with open(data_path, "rb") as fd:
                contents = fd.read()
                await connection.send_bytes(contents)     
                  
    # async def broadcast_combined(self, data):
    #     for connection in self.active_connections:
    #         await connection.send_bytes(data)

    async def broadcast_json(self, data):
        for connection in self.active_connections:
            await connection.send_text(data)

    async def broadcast_text(self, data, sender_id):
        for connection in self.active_connections:
            await connection.send_text("{}: {}".format(sender_id, data))


manager_json = ConnectionManager()
manager_combined = ConnectionManager()
manager_audio = ConnectionManager()
manager_text = ConnectionManager()


@app_ws.websocket("/ws/json/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await manager_json.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await manager_json.broadcast_json(data)
    except WebSocketDisconnect:
        manager_json.disconnect(websocket)


@app_ws.websocket("/ws/audio/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await manager_audio.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            print("in websocket")
            await websocket.send_text(f"Success audio!")
            await manager_audio.broadcast_audio(data)
    except WebSocketDisconnect:
        print("sending audio failed")
        manager_audio.disconnect(websocket)
        
@app_ws.websocket("/ws/combined/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await manager_combined.connect(websocket)
    # print("connecting combined websocket!")
    try:
        while True:
            data = await websocket.receive_text()
            # print("in websocket")
            await websocket.send_text(f"Success combined!")
            # print("in websocket")
            await manager_combined.broadcast_combined(data)
    except WebSocketDisconnect:
        # print("combined file sent failed")
        manager_combined.disconnect(websocket)


@app_ws.websocket("/ws/text/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await manager_text.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await manager_text.broadcast_text(data, client_id)
    except WebSocketDisconnect:
        manager_text.disconnect(websocket)
        
        
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app_ws, host="0.0.0.0", port=8080)
