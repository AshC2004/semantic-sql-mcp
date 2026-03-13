from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel
import db

app = FastAPI(title="Semantic Mapper", version="1.0.0")


@app.on_event("startup")
def startup():
    db.setup()


@app.get("/concepts")
def list_concepts():
    return db.get_concepts()


@app.get("/concepts/{name}/columns")
def concept_columns(name: str):
    cols = db.get_concept_columns(name)
    if not cols:
        raise HTTPException(404, f"Concept '{name}' not found or has no tagged columns")
    return cols


@app.get("/tags")
def all_tags():
    return db.all_tags()


@app.get("/join-path")
def join_path(
    from_table: str = Query(..., description="Source table name"),
    to_table: str   = Query(..., description="Target table name"),
):
    suggestions = db.get_join_suggestions(from_table, to_table)
    if not suggestions:
        raise HTTPException(404, f"No shared semantic concepts between '{from_table}' and '{to_table}'")
    return {
        "from": from_table,
        "to": to_table,
        "joins": suggestions,
        "sql_hint": "JOIN " + to_table + " ON " + suggestions[0]["join_condition"],
    }


class TagRequest(BaseModel):
    concept: str
    schema_name: str = "public"


@app.post("/columns/{table}/{column}/tag", status_code=201)
def tag(table: str, column: str, body: TagRequest):
    db.tag_column(table, column, body.concept, body.schema_name)
    return {"tagged": f"{body.schema_name}.{table}.{column}", "concept": body.concept}


@app.delete("/columns/{table}/{column}/tag")
def untag(table: str, column: str, schema_name: str = "public"):
    db.untag_column(table, column, schema_name)
    return {"untagged": f"{schema_name}.{table}.{column}"}
