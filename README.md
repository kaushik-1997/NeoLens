# GraphLens: PDF → Neo4j Graph + Vector RAG (FastAPI + React)

Upload PDFs → build KG with **LLMGraphTransformer** → store vectors → ask questions with citations.

## Run (Docker)
```bash
export GEMINI_API_KEY=your_gemini_api_key
docker compose up -d --build
# UI: http://localhost:5173  API: http://localhost:8000/docs
```

## Run (Local)
```bash
# Neo4j
docker run -p7474:7474 -p7687:7687 -e NEO4J_AUTH=neo4j/test neo4j:5.21

# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GEMINI_API_KEY=your_gemini_api_key
export NEO4J_URI=bolt://localhost:7687 NEO4J_USERNAME=neo4j NEO4J_PASSWORD=test
export UPLOAD_DIR=./data/uploads
uvicorn app.main:app --reload --port 8000

# Frontend
cd ../frontend
npm i
npm run dev
```
