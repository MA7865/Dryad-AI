from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from backend.app.schemas.chatbot import ChatbotRequest, ChatbotResponse
from modules.chatbot.service import ChatbotError, answer_question

router = APIRouter(tags=["Chatbot"])


@router.post("/api/v1/chatbot", response_model=ChatbotResponse)
def chat(request: ChatbotRequest):
    try:
        return answer_question(request.question, request.history)
    except ChatbotError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/chatbot", include_in_schema=False)
def chatbot_page():
    page = Path(__file__).resolve().parents[3] / "modules" / "chatbot" / "static" / "index.html"
    return FileResponse(page)
