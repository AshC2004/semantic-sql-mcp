from dotenv import load_dotenv
load_dotenv()

import json
import os
import urllib.error
import urllib.request

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel
import db

AC_URL = os.environ.get("ACCESS_CONTROL_URL", "http://localhost:8001")

app = FastAPI(title="Semantic Mapper", version="1.0.0")


def require_auth(x_api_key: str | None = Header(default=None)):
    if not x_api_key:
        raise HTTPException(401, "Missing X-Api-Key header")
    try:
        req = urllib.request.Request(
            f"{AC_URL}/verify",
            headers={"X-Api-Key": x_api_key},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise HTTPException(e.code, "Invalid API key")
        raise HTTPException(502, f"Access Control error: {e}")
    except Exception as e:
        raise HTTPException(503, f"Access Control service unreachable at {AC_URL}: {e}")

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
def tag(table: str, column: str, body: TagRequest, user=Depends(require_auth)):
    db.tag_column(table, column, body.concept, body.schema_name)
    return {"tagged": f"{body.schema_name}.{table}.{column}", "concept": body.concept}


@app.delete("/columns/{table}/{column}/tag")
def untag(table: str, column: str, schema_name: str = "public", user=Depends(require_auth)):
    db.untag_column(table, column, schema_name)
    return {"untagged": f"{schema_name}.{table}.{column}"}
