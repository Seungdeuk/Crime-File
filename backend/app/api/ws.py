"""WS 라우트(얇은 껍데기). 프로토콜은 realtime.hub.Hub.serve 가 처리한다."""
from fastapi import APIRouter, WebSocket

router = APIRouter()


@router.websocket("/rooms/{code}/ws")
async def room_ws(websocket: WebSocket, code: str) -> None:
    await websocket.app.state.hub.serve(websocket, code)
