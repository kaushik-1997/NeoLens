from typing import List, Dict, Tuple
from langchain_community.vectorstores import Neo4jVector
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import (
    RunnableBranch,
    RunnableLambda,
    RunnableParallel,
    RunnablePassthrough,
)
from langchain_core.messages import AIMessage, HumanMessage
from langchain_community.graphs import Neo4jGraph
from pydantic import BaseModel, Field
import re
from .settings import settings

PROMPT = ChatPromptTemplate.from_messages([
    ("human", """You are an expert assistant that provides clear, precise, and well-structured answers based on document content.

INSTRUCTIONS:
- Answer ONLY based on the provided context
- Provide answers in a clear, point-wise format when appropriate
- Be precise and concise in your responses
- Use bullet points or numbered lists to organize information clearly
- If the context doesn't contain enough information, state "I don't have sufficient information to answer this question."
- Focus on accuracy and clarity over lengthy explanations
- Extract the most relevant and important information from the context

CONTEXT:
{context}

QUESTION: {question}

ANSWER:""")
])

# Entity extraction for structured retrieval
class Entities(BaseModel):
    """Identifying information about entities."""
    names: List[str] = Field(
        ...,
        description="All the person, organization, or business entities that appear in the text",
    )

# Chat history condensation template
CONDENSE_QUESTION_PROMPT = ChatPromptTemplate.from_template(
    """Given the following conversation and a follow up question, rephrase the follow up question to be a standalone question.
Chat History:
{chat_history}
Follow Up Input: {question}
Standalone question:"""
)

# Mock LLM for testing when Gemini quota is exceeded
class MockChatLLM:
    def invoke(self, data, **kwargs):
        question = data.get("question", "")
        context = data.get("context", "")
        return f"Mock response for question: '{question}'. Context provided but Gemini quota exceeded. Please check your Gemini API billing to enable full functionality."

class GraphRAG:
    def __init__(self):
        self.embeddings = HuggingFaceEmbeddings(model_name=settings.embed_model)
        
        # Initialize Neo4j graph
        self.graph = Neo4jGraph(
            url=settings.neo4j_uri,
            username=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        
        # Initialize vector store with hybrid search
        try:
            self.vs = Neo4jVector.from_existing_graph(
                embedding=self.embeddings,
                url=settings.neo4j_uri,
                username=settings.neo4j_user,
                password=settings.neo4j_password,
                search_type="hybrid",
                node_label="Chunk",
                text_node_properties=["text"],
                embedding_node_property="embedding",
            )
        except Exception as e:
            print(f"Warning: Could not initialize hybrid search, falling back to vector search: {e}")
            self.vs = Neo4jVector(
                embedding=self.embeddings,
                url=settings.neo4j_uri,
                username=settings.neo4j_user,
                password=settings.neo4j_password,
                index_name="chunk_idx",
                node_label="Chunk",
                text_node_property="text",
                embedding_node_property="embedding",
            )
        
        # Initialize LLM
        try:
            self.llm = ChatGoogleGenerativeAI(
                model="gemini-1.5-flash",
                temperature=0,
                google_api_key=settings.gemini_api_key
            )
            self.use_mock = False
        except Exception as e:
            print(f"Warning: Could not initialize Gemini Chat LLM: {e}")
            print("Using mock Chat LLM for testing purposes.")
            self.llm = MockChatLLM()
            self.use_mock = True
        
        # Entity extraction chain
        if not self.use_mock:
            entity_prompt = ChatPromptTemplate.from_messages([
                ("system", "You are extracting organization and person entities from the text."),
                ("human", "Use the given format to extract information from the following input: {question}"),
            ])
            self.entity_chain = entity_prompt | self.llm.with_structured_output(Entities)
        
        # Initialize fulltext index for entities
        self._init_fulltext_index()
    
    def _init_fulltext_index(self):
        """Initialize fulltext index for entity search"""
        try:
            self.graph.query("CREATE FULLTEXT INDEX entity IF NOT EXISTS FOR (e:__Entity__) ON EACH [e.id]")
        except Exception as e:
            print(f"Note: Fulltext index might already exist or entities not available: {e}")
    
    def remove_lucene_chars(self, text: str) -> str:
        """Remove Lucene special characters"""
        special_chars = ['+', '-', '&', '|', '!', '(', ')', '{', '}', '[', ']', '^', '~', '*', '?', ':', '"', "'"]
        for char in special_chars:
            text = text.replace(char, ' ')
        return text
    
    def generate_full_text_query(self, input_text: str) -> str:
        """Generate a full-text search query for entity matching"""
        full_text_query = ""
        words = [el for el in self.remove_lucene_chars(input_text).split() if el]
        if not words:
            return ""
        
        for word in words[:-1]:
            full_text_query += f" {word}~2 AND"
        full_text_query += f" {words[-1]}~2"
        return full_text_query.strip()
    
    def structured_retriever(self, question: str) -> str:
        """Retrieve structured data from knowledge graph based on entities"""
        if self.use_mock:
            return ""
            
        result = ""
        try:
            entities = self.entity_chain.invoke({"question": question})
            for entity in entities.names:
                print(f"Getting Entity: {entity}")
                response = self.graph.query(
                    """CALL db.index.fulltext.queryNodes('entity', $query, {limit:2})
                    YIELD node,score
                    CALL {
                      WITH node
                      MATCH (node)-[r:!MENTIONS]->(neighbor)
                      RETURN node.id + ' - ' + type(r) + ' -> ' + neighbor.id AS output
                      UNION ALL
                      WITH node
                      MATCH (node)<-[r:!MENTIONS]-(neighbor)
                      RETURN neighbor.id + ' - ' + type(r) + ' -> ' +  node.id AS output
                    }
                    RETURN output LIMIT 50
                    """,
                    {"query": self.generate_full_text_query(entity)},
                )
                result += "\n".join([el["output"] for el in response])
        except Exception as e:
            print(f"Structured retrieval failed: {e}")
        
        return result
    
    def hybrid_retriever(self, question: str) -> str:
        """Combine structured and unstructured data retrieval"""
        print(f"Search query: {question}")
        
        # Get structured data from knowledge graph
        structured_data = self.structured_retriever(question)
        
        # Get unstructured data from vector search
        try:
            docs = self.vs.similarity_search(question, k=6)
            unstructured_data = [doc.page_content for doc in docs]
        except Exception as e:
            print(f"Vector search failed: {e}")
            unstructured_data = []
        
        # Combine both types of data
        final_data = f"""Structured data:
{structured_data}

Unstructured data:
{"#Document ".join(unstructured_data)}"""
        
        return final_data
    
    def _format_chat_history(self, chat_history: List[Tuple[str, str]]) -> List:
        """Format chat history for conversation context"""
        buffer = []
        for human, ai in chat_history:
            buffer.append(HumanMessage(content=human))
            buffer.append(AIMessage(content=ai))
        return buffer
    
    def answer(self, question: str, k: int = 6, chat_history: List[Tuple[str, str]] = None) -> Dict:
        """Enhanced answer method with hybrid retrieval and chat history support"""
        
        # Create search query chain with chat history support
        _search_query = RunnableBranch(
            # If input includes chat_history, condense it with the follow-up question
            (
                RunnableLambda(lambda x: bool(x.get("chat_history"))).with_config(
                    run_name="HasChatHistoryCheck"
                ),
                RunnablePassthrough.assign(
                    chat_history=lambda x: self._format_chat_history(x["chat_history"])
                )
                | CONDENSE_QUESTION_PROMPT
                | self.llm
                | StrOutputParser(),
            ),
            # Else, just pass through the question
            RunnableLambda(lambda x: x["question"]),
        )
        
        if self.use_mock:
            context = self.hybrid_retriever(question)
            ans = self.llm.invoke({"question": question, "context": context})
        else:
            # Create the enhanced RAG chain
            chain = (
                RunnableParallel(
                    {
                        "context": _search_query | self.hybrid_retriever,
                        "question": RunnablePassthrough(),
                    }
                )
                | PROMPT
                | self.llm
                | StrOutputParser()
            )
            
            # Invoke the chain
            input_data = {"question": question}
            if chat_history:
                input_data["chat_history"] = chat_history
                
            ans = chain.invoke(input_data)
        
        return {"answer": ans, "sources": []}