from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .settings import settings
from .models import AskRequest, AskResponse, UploadResponse
from .ingestion import Ingestor
from .rag import GraphRAG

app = FastAPI(title="GraphLens — LLMGraphTransformer RAG API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ingestor = Ingestor()
rag = GraphRAG()

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/debug/graph")
def debug_graph():
    """Debug endpoint to check graph database content"""
    try:
        # Get basic statistics
        node_count = ingestor.graph.query("MATCH (n) RETURN count(n) as count")[0]['count']
        rel_count = ingestor.graph.query("MATCH ()-[r]->() RETURN count(r) as count")[0]['count']
        
        # Get node labels
        labels_result = ingestor.graph.query("CALL db.labels() YIELD label RETURN label")
        labels = [item['label'] for item in labels_result]
        
        # Get relationship types
        rel_types_result = ingestor.graph.query("CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType")
        rel_types = [item['relationshipType'] for item in rel_types_result]
        
        # Get sample entities if they exist
        sample_entities = []
        try:
            entities_result = ingestor.graph.query("MATCH (e:__Entity__) RETURN e.id as id LIMIT 10")
            sample_entities = [item['id'] for item in entities_result]
        except:
            pass
        
        # Get sample relationships
        sample_relationships = []
        try:
            rel_result = ingestor.graph.query("""
                MATCH (a)-[r]->(b) 
                RETURN a.id as source, type(r) as relationship, b.id as target 
                LIMIT 10
            """)
            sample_relationships = [
                f"{item['source']} -> {item['relationship']} -> {item['target']}" 
                for item in rel_result
            ]
        except:
            pass
        
        return {
            "database_stats": {
                "total_nodes": node_count,
                "total_relationships": rel_count,
                "node_labels": labels,
                "relationship_types": rel_types
            },
            "sample_data": {
                "entities": sample_entities,
                "relationships": sample_relationships
            }
        }
    except Exception as e:
        return {"error": str(e)}

@app.get("/debug/test-graph-extraction")
def test_graph_extraction():
    """Test endpoint to validate graph extraction with simple text"""
    try:
        from langchain.schema import Document
        
        # Test with simple, clear text that should generate entities and relationships
        test_text = """
        John Smith works at Microsoft Corporation as a Software Engineer. 
        He is located in Seattle, Washington. 
        Microsoft is a technology company founded by Bill Gates.
        John Smith reports to Sarah Johnson, who is the Engineering Manager.
        """
        
        test_doc = Document(
            page_content=test_text,
            metadata={"doc": "test", "page": 1}
        )
        
        if not ingestor.transformer:
            return {"error": "Graph transformer not available", "llm_type": type(ingestor.llm).__name__}
        
        # Test the transformation
        try:
            graph_docs = ingestor.transformer.convert_to_graph_documents([test_doc])
            
            result = {
                "success": True,
                "graph_documents_count": len(graph_docs),
                "details": []
            }
            
            for i, graph_doc in enumerate(graph_docs):
                doc_info = {
                    "doc_index": i,
                    "nodes_count": len(graph_doc.nodes),
                    "relationships_count": len(graph_doc.relationships),
                    "nodes": [{"id": node.id, "type": getattr(node, 'type', 'Unknown')} for node in graph_doc.nodes],
                    "relationships": [
                        {
                            "source": rel.source.id,
                            "type": rel.type,
                            "target": rel.target.id
                        }
                        for rel in graph_doc.relationships
                    ]
                }
                result["details"].append(doc_info)
            
            return result
            
        except Exception as transform_error:
            return {
                "error": f"Graph transformation test failed: {str(transform_error)}",
                "llm_available": not isinstance(ingestor.llm, type(ingestor).MockLLM),
                "llm_type": type(ingestor.llm).__name__
            }
            
    except Exception as e:
        return {"error": f"Test setup failed: {str(e)}"}

@app.get("/debug/logs")
def get_recent_logs():
    """Get recent log entries"""
    try:
        from pathlib import Path
        import json
        
        logs_dir = Path("logs")
        debug_dir = logs_dir / "debug"
        
        # Get recent debug files
        debug_files = []
        if debug_dir.exists():
            debug_files = sorted(debug_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:5]
        
        # Read recent debug data
        recent_ingestions = []
        for file_path in debug_files:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    recent_ingestions.append({
                        "filename": file_path.name,
                        "pdf_name": data.get("pdf_name"),
                        "start_time": data.get("start_time"),
                        "processing_time": data.get("processing_time_seconds"),
                        "chunks_created": data.get("chunks_created"),
                        "graph_extraction": data.get("graph_extraction", {}),
                        "vector_storage": data.get("vector_storage", {}),
                        "neo4j_stats": data.get("neo4j_stats", {})
                    })
            except Exception as e:
                recent_ingestions.append({"error": f"Failed to read {file_path.name}: {str(e)}"})
        
        # Get main log file content (last 50 lines)
        log_content = []
        log_file = logs_dir / "ingestion.log"
        if log_file.exists():
            try:
                with open(log_file, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                    log_content = lines[-50:]  # Last 50 lines
            except Exception as e:
                log_content = [f"Error reading log file: {str(e)}"]
        
        return {
            "recent_ingestions": recent_ingestions,
            "recent_logs": log_content,
            "log_files_available": {
                "main_log": str(log_file) if log_file.exists() else None,
                "debug_files_count": len(debug_files)
            }
        }
    except Exception as e:
        return {"error": str(e)}

@app.post("/upload", response_model=UploadResponse)
async def upload(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file")
    dest_dir = Path(settings.upload_dir); dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / file.filename
    with dest.open("wb") as f:
        f.write(await file.read())
    ingestor.ingest_pdf(dest)
    return UploadResponse(filename=file.filename, processed=True)

@app.post("/ask", response_model=AskResponse)
async def ask(payload: AskRequest):
    out = rag.answer(
        payload.question, 
        k=payload.top_k, 
        chat_history=payload.chat_history
    )
    return AskResponse(answer=out["answer"], sources=out["sources"])