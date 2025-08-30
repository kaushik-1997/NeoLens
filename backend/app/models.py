from pydantic import BaseModel
from typing import List, Optional, Tuple

class AskRequest(BaseModel):
    question: str
    top_k: int = 6
    chat_history: Optional[List[Tuple[str, str]]] = None

class Source(BaseModel):
    doc: str
    page: int | None = None
    snippet: Optional[str] = None

class AskResponse(BaseModel):
    answer: str
    sources: List[Source]

class UploadResponse(BaseModel):
    filename: str
    processed: bool