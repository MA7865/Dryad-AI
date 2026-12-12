from pydantic import BaseModel, Field


class ChatbotRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=8)


class ChatbotResponse(BaseModel):
    answer: str
    sources: list[str]
    success: bool
