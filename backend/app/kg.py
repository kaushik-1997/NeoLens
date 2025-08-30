from neo4j import GraphDatabase
from .settings import settings

_driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))

def get_driver():
    return _driver

SCHEMA_STATEMENTS = [
    "CREATE CONSTRAINT doc_id IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE",
    "CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (c:Chunk) REQUIRE c.id IS UNIQUE"
]

CREATE_VECTOR_INDEX = """
CREATE VECTOR INDEX chunk_idx IF NOT EXISTS
FOR (c:Chunk) ON (c.embedding)
OPTIONS { indexConfig: { `vector.dimensions`: $dim, `vector.similarity_function`: 'cosine' } }
"""

def init_schema(dim: int = 384):
    with _driver.session() as s:
        for statement in SCHEMA_STATEMENTS:
            s.run(statement)
        s.run(CREATE_VECTOR_INDEX, dim=dim)