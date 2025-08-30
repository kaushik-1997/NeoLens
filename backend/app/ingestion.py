import uuid
import logging
import json
import re
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Tuple
from langchain.schema import Document
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_experimental.graph_transformers import LLMGraphTransformer
from langchain_community.graphs import Neo4jGraph
from langchain_community.vectorstores import Neo4jVector
from langchain_huggingface import HuggingFaceEmbeddings
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from .settings import settings
from .kg import init_schema
from .utils.pdf import extract_pages, chunk_text

# Mock LLM for testing when OpenAI quota is exceeded
def extract_entities_and_relations(text: str, llm, logger) -> Tuple[List[Dict], List[Dict]]:
    """Custom entity and relationship extraction using Gemini directly."""
    
    prompt_template = """
    You are an expert at extracting entities and relationships from text for a knowledge graph.
    
    Given the following text, extract:
    1. ENTITIES: Important people, organizations, concepts, locations, events, etc.
    2. RELATIONSHIPS: How these entities are connected
    
    Format your response as valid JSON with this exact structure:
    {{
        "entities": [
            {{"id": "unique_id", "label": "EntityType", "properties": {{"name": "entity_name", "description": "brief_description"}}}}
        ],
        "relationships": [
            {{"source": "entity_id1", "target": "entity_id2", "type": "RELATIONSHIP_TYPE", "properties": {{"description": "relationship_description"}}}}
        ]
    }}
    
    Guidelines:
    - Use consistent entity IDs (lowercase, no spaces, use underscores)
    - Entity labels should be categories like Person, Organization, Concept, Location, etc.
    - Relationship types should be descriptive like WORKS_FOR, LOCATED_IN, RELATED_TO, etc.
    - Focus on the most important entities and relationships
    - Limit to top 10 entities and 10 relationships per chunk
    
    Text to analyze:
    {text}
    
    JSON Response:
    """
    
    try:
        prompt = ChatPromptTemplate.from_template(prompt_template)
        chain = prompt | llm | StrOutputParser()
        
        response = chain.invoke({"text": text})
        logger.info(f"Raw LLM response: {response[:500]}...")
        
        # Try to extract JSON from response
        response = response.strip()
        if response.startswith("```json"):
            response = response.replace("```json", "").replace("```", "").strip()
        elif response.startswith("```"):
            response = response.replace("```", "").strip()
            
        # Parse JSON
        data = json.loads(response)
        
        entities = data.get("entities", [])
        relationships = data.get("relationships", [])
        
        logger.info(f"Extracted {len(entities)} entities and {len(relationships)} relationships")
        return entities, relationships
        
    except json.JSONDecodeError as e:
        logger.error(f"JSON parsing error: {e}")
        logger.error(f"Response was: {response}")
        return [], []
    except Exception as e:
        logger.error(f"Entity extraction error: {e}")
        return [], []


def create_graph_nodes_and_relations(entities: List[Dict], relationships: List[Dict], graph: Neo4jGraph, chunk_id: str, logger):
    """Create nodes and relationships in Neo4j graph."""
    try:
        created_entities = 0
        created_relationships = 0
        
        # Create entity nodes
        for entity in entities:
            try:
                entity_id = entity.get("id", "")
                label = entity.get("label", "Entity")
                properties = entity.get("properties", {})
                
                if not entity_id:
                    continue
                    
                # Clean the label (remove spaces, special chars)
                label = re.sub(r'[^a-zA-Z0-9]', '', label)
                if not label:
                    label = "Entity"
                
                # Prepare properties
                node_props = {
                    "id": entity_id,
                    "name": properties.get("name", entity_id),
                    "description": properties.get("description", ""),
                    "chunk_id": chunk_id
                }
                
                # Create node with dynamic label
                cypher = f"""
                MERGE (n:{label} {{id: $id}})
                SET n += $properties
                RETURN n
                """
                
                result = graph.query(cypher, {"id": entity_id, "properties": node_props})
                created_entities += 1
                logger.debug(f"Created entity: {entity_id} ({label})")
                
            except Exception as e:
                logger.error(f"Error creating entity {entity.get('id', 'unknown')}: {e}")
        
        # Create relationships
        for relation in relationships:
            try:
                source_id = relation.get("source", "")
                target_id = relation.get("target", "")
                rel_type = relation.get("type", "RELATED_TO")
                rel_props = relation.get("properties", {})
                
                if not source_id or not target_id:
                    continue
                
                # Clean relationship type
                rel_type = re.sub(r'[^a-zA-Z0-9_]', '_', rel_type.upper())
                
                cypher = f"""
                MATCH (a {{id: $source_id}})
                MATCH (b {{id: $target_id}})
                MERGE (a)-[r:{rel_type}]->(b)
                SET r += $properties
                RETURN r
                """
                
                result = graph.query(cypher, {
                    "source_id": source_id,
                    "target_id": target_id,
                    "properties": rel_props
                })
                
                if result:
                    created_relationships += 1
                    logger.debug(f"Created relationship: {source_id} -[{rel_type}]-> {target_id}")
                
            except Exception as e:
                logger.error(f"Error creating relationship {relation.get('source', '')} -> {relation.get('target', '')}: {e}")
        
        logger.info(f"Graph creation completed: {created_entities} entities, {created_relationships} relationships")
        return created_entities, created_relationships
        
    except Exception as e:
        logger.error(f"Graph creation error: {e}")
        return 0, 0


class MockLLM:
    def invoke(self, messages, **kwargs):
        # Return a simple mock response
        return "This is a mock response for testing purposes."
    
    def generate(self, *args, **kwargs):
        from langchain_core.outputs import LLMResult, Generation
        return LLMResult(generations=[[Generation(text="Mock entity extraction result")]])

def setup_logging():
    """Setup logging configuration for ingestion process"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    # Create formatters
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Setup main logger
    logger = logging.getLogger('ingestion')
    logger.setLevel(logging.INFO)
    
    # File handler for all logs
    file_handler = logging.FileHandler(log_dir / 'ingestion.log')
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    return logger

def save_debug_data(filename: str, data: dict):
    """Save debug data to JSON file"""
    debug_dir = Path("logs/debug")
    debug_dir.mkdir(parents=True, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    debug_file = debug_dir / f"{timestamp}_{filename}.json"
    
    with open(debug_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False, default=str)
    
    return debug_file

def _make_llm():
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for LLMGraphTransformer.")
    
    try:
        return ChatGoogleGenerativeAI(
            model="gemini-1.5-flash",
            temperature=0,
            google_api_key=settings.gemini_api_key
        )
    except Exception as e:
        print(f"Warning: Could not initialize Gemini LLM: {e}")
        print("Using mock LLM for testing purposes.")
        return MockLLM()

class Ingestor:
    def __init__(self):
        # Setup logging
        self.logger = setup_logging()
        self.logger.info("Initializing Ingestor...")
        
        self.graph = Neo4jGraph(
            url=settings.neo4j_uri,
            username=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        self.logger.info(f"Connected to Neo4j at {settings.neo4j_uri}")
        
        self.llm = _make_llm()
        
        # Use custom graph extraction instead of problematic LLMGraphTransformer
        self.use_custom_extraction = True
        self.logger.info("Using custom graph extraction to avoid Pydantic validation issues")
            
        self.embeddings = HuggingFaceEmbeddings(model_name=settings.embed_model)
        self.logger.info(f"Embeddings model loaded: {settings.embed_model}")
        
        init_schema(384)
        self.logger.info("Neo4j schema initialized")

    def _docs_from_pdf(self, pdf_path: Path) -> List[Document]:
        title = pdf_path.stem
        docs: List[Document] = []
        for p in extract_pages(str(pdf_path)):
            for ch in chunk_text(p["text"]):
                docs.append(Document(page_content=ch, metadata={"doc": title, "page": p["page"]}))
        return docs

    def ingest_pdf(self, pdf_path: Path):
        start_time = datetime.now()
        self.logger.info(f"Starting PDF ingestion: {pdf_path.name}")
        
        # Initialize debug data structure
        debug_data = {
            "pdf_name": pdf_path.name,
            "start_time": start_time.isoformat(),
            "chunks_created": 0,
            "graph_extraction": {
                "enabled": self.use_custom_extraction and not isinstance(self.llm, MockLLM),
                "method": "custom_extraction",
                "entities_extracted": 0,
                "relationships_extracted": 0,
                "sample_entities": [],
                "sample_relationships": [],
                "errors": []
            },
            "neo4j_stats": {
                "before": {},
                "after": {}
            },
            "vector_storage": {
                "success": False,
                "error": None
            }
        }
        
        try:
            # Get initial Neo4j stats
            debug_data["neo4j_stats"]["before"] = self._get_neo4j_stats()
            
            docs = self._docs_from_pdf(pdf_path)
            debug_data["chunks_created"] = len(docs)
            self.logger.info(f"Created {len(docs)} document chunks for processing")

            # Save sample chunk content for debugging
            if docs:
                debug_data["sample_chunk"] = {
                    "content": docs[0].page_content[:500],
                    "metadata": docs[0].metadata
                }

            # Custom graph extraction (bypassing problematic LLMGraphTransformer)
            if self.use_custom_extraction and not isinstance(self.llm, MockLLM):
                try:
                    self.logger.info("Starting custom graph extraction...")
                    
                    total_entities = 0
                    total_relationships = 0
                    
                    # Process each chunk for entity extraction
                    for i, doc in enumerate(docs):
                        try:
                            chunk_id = f"{pdf_path.stem}_chunk_{i}"
                            self.logger.info(f"Processing chunk {i+1}/{len(docs)} for entity extraction")
                            
                            # Extract entities and relationships using our custom function
                            entities, relationships = extract_entities_and_relations(
                                doc.page_content, 
                                self.llm, 
                                self.logger
                            )
                            
                            if entities or relationships:
                                # Create nodes and relationships in Neo4j
                                created_entities, created_relationships = create_graph_nodes_and_relations(
                                    entities, 
                                    relationships, 
                                    self.graph, 
                                    chunk_id, 
                                    self.logger
                                )
                                
                                total_entities += created_entities
                                total_relationships += created_relationships
                                
                                # Save sample data for debugging (first few chunks only)
                                if i < 3:
                                    debug_data["graph_extraction"]["sample_entities"].extend(entities[:3])
                                    debug_data["graph_extraction"]["sample_relationships"].extend(relationships[:3])
                            
                        except Exception as chunk_error:
                            self.logger.error(f"Error processing chunk {i+1}: {chunk_error}")
                            debug_data["graph_extraction"]["errors"].append(f"Chunk {i+1} error: {str(chunk_error)}")
                            continue
                    
                    debug_data["graph_extraction"]["entities_extracted"] = total_entities
                    debug_data["graph_extraction"]["relationships_extracted"] = total_relationships
                    
                    self.logger.info(f"Custom graph extraction completed: {total_entities} entities, {total_relationships} relationships")
                    
                except Exception as e:
                    error_msg = f"Custom graph extraction failed: {str(e)}"
                    self.logger.error(error_msg)
                    debug_data["graph_extraction"]["errors"].append(error_msg)
                    debug_data["graph_extraction"]["enabled"] = False
            else:
                self.logger.info("Skipping graph extraction (disabled or mock LLM)")

            # Vector storage
            try:
                self.logger.info("Starting vector storage...")
                Neo4jVector.from_documents(
                    documents=docs,
                    embedding=self.embeddings,
                    url=settings.neo4j_uri,
                    username=settings.neo4j_user,
                    password=settings.neo4j_password,
                    index_name="chunk_idx",
                    node_label="Chunk",
                    text_node_property="text",
                    embedding_node_property="embedding",
                )
                debug_data["vector_storage"]["success"] = True
                self.logger.info("Vector storage completed successfully")
            except Exception as e:
                error_msg = f"Vector storage failed: {str(e)}"
                self.logger.error(error_msg)
                debug_data["vector_storage"]["error"] = error_msg
                debug_data["vector_storage"]["success"] = False
            
            # Get final Neo4j stats
            debug_data["neo4j_stats"]["after"] = self._get_neo4j_stats()
            
            # Calculate processing time
            end_time = datetime.now()
            debug_data["end_time"] = end_time.isoformat()
            debug_data["processing_time_seconds"] = (end_time - start_time).total_seconds()
            
            # Save debug data to file
            debug_file = save_debug_data(f"ingestion_{pdf_path.stem}", debug_data)
            self.logger.info(f"Debug data saved to: {debug_file}")
            
            # Log summary
            self._log_ingestion_summary(debug_data)
            
            return {"title": pdf_path.stem, "chunks_indexed": len(docs)}
            
        except Exception as e:
            error_msg = f"PDF ingestion failed: {str(e)}"
            self.logger.error(error_msg)
            debug_data["fatal_error"] = error_msg
            debug_data["end_time"] = datetime.now().isoformat()
            
            # Save debug data even on failure
            debug_file = save_debug_data(f"ingestion_failed_{pdf_path.stem}", debug_data)
            self.logger.error(f"Debug data saved to: {debug_file}")
            
            raise
    
    def _get_neo4j_stats(self) -> dict:
        """Get current Neo4j database statistics"""
        try:
            stats = {}
            
            # Basic counts
            stats["total_nodes"] = self.graph.query("MATCH (n) RETURN count(n) as count")[0]['count']
            stats["total_relationships"] = self.graph.query("MATCH ()-[r]->() RETURN count(r) as count")[0]['count']
            
            # Entity nodes
            try:
                stats["entity_nodes"] = self.graph.query("MATCH (e:__Entity__) RETURN count(e) as count")[0]['count']
            except:
                stats["entity_nodes"] = 0
            
            # Chunk nodes
            try:
                stats["chunk_nodes"] = self.graph.query("MATCH (c:Chunk) RETURN count(c) as count")[0]['count']
            except:
                stats["chunk_nodes"] = 0
            
            # Node labels
            try:
                labels_result = self.graph.query("CALL db.labels() YIELD label RETURN label")
                stats["node_labels"] = [item['label'] for item in labels_result]
            except:
                stats["node_labels"] = []
            
            # Relationship types
            try:
                rel_types_result = self.graph.query("CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType")
                stats["relationship_types"] = [item['relationshipType'] for item in rel_types_result]
            except:
                stats["relationship_types"] = []
            
            return stats
        except Exception as e:
            self.logger.error(f"Failed to get Neo4j stats: {e}")
            return {"error": str(e)}
    
    def _log_ingestion_summary(self, debug_data: dict):
        """Log a summary of the ingestion process"""
        self.logger.info("=== INGESTION SUMMARY ===")
        self.logger.info(f"PDF: {debug_data['pdf_name']}")
        self.logger.info(f"Processing time: {debug_data.get('processing_time_seconds', 0):.2f} seconds")
        self.logger.info(f"Chunks created: {debug_data['chunks_created']}")
        
        if debug_data["graph_extraction"]["enabled"]:
            graph_data = debug_data["graph_extraction"]
            self.logger.info(f"Graph extraction method: {graph_data.get('method', 'unknown')}")
            self.logger.info(f"Entities extracted: {graph_data.get('entities_extracted', 0)}")
            self.logger.info(f"Relationships extracted: {graph_data.get('relationships_extracted', 0)}")
        else:
            self.logger.info("Graph extraction: DISABLED")
        
        # Neo4j stats comparison
        before = debug_data["neo4j_stats"]["before"]
        after = debug_data["neo4j_stats"]["after"]
        
        if before and after:
            nodes_added = after.get("total_nodes", 0) - before.get("total_nodes", 0)
            rels_added = after.get("total_relationships", 0) - before.get("total_relationships", 0)
            
            self.logger.info(f"Neo4j nodes added: {nodes_added}")
            self.logger.info(f"Neo4j relationships added: {rels_added}")
        
        self.logger.info(f"Vector storage: {'SUCCESS' if debug_data['vector_storage']['success'] else 'FAILED'}")
        self.logger.info("=== END SUMMARY ===")

    def _docs_from_pdf(self, pdf_path: Path) -> List[Document]:
        title = pdf_path.stem
        docs: List[Document] = []
        for p in extract_pages(str(pdf_path)):
            for ch in chunk_text(p["text"]):
                docs.append(Document(page_content=ch, metadata={"doc": title, "page": p["page"]}))
        return docs