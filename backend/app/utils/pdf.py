import fitz
from typing import List, Dict

def extract_pages(pdf_path: str) -> List[Dict]:
    pdf = fitz.open(pdf_path)
    pages = []
    for i in range(len(pdf)):
        text = pdf[i].get_text("text")
        pages.append({"page": i + 1, "text": text})
    return pages

def chunk_text(text: str, max_chars: int = 2000, overlap: int = 200) -> List[str]:
    """
    Improved chunking for better relationship extraction.
    Larger chunks help LLM understand context better for entity relationships.
    """
    paras = [p.strip() for p in text.split("\n") if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) + 1 <= max_chars:
            cur = (cur + "\n" + p).strip()
        else:
            if cur: chunks.append(cur)
            cur = (chunks[-1][-overlap:] + "\n" + p).strip() if chunks and overlap else p
    if cur: chunks.append(cur)
    return chunks