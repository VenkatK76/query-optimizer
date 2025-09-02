import os
import argparse
import json
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import SQLAlchemyError
from gemini_client import extract_table_names_from_query, build_prompt_payload, query_gemini_and_parse

# Load .env (if present)
load_dotenv()

# DB env keys
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_NAME = os.getenv("DB_NAME")

def has_db_creds() -> bool:
    return all([DB_HOST, DB_USER, DB_PASSWORD, DB_NAME])

def create_db_engine():
    # mysql+pymysql://user:pass@host:port/dbname
    uri = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    return create_engine(uri, pool_pre_ping=True, future=True)

def fetch_schema_for_tables(engine, tables):
    """
    Given an engine and list of table names, return concatenated SHOW CREATE TABLE outputs.
    """
    schema_snippets = []
    with engine.connect() as conn:
        for t in tables:
            try:
                # Use parameterized text to avoid injection (table names are identifiers; we'll be conservative)
                res = conn.execute(text(f"SHOW CREATE TABLE `{t}`"))
                row = res.fetchone()
                if row and len(row) >= 2:
                    create_sql = row[1]
                    schema_snippets.append(create_sql)
            except SQLAlchemyError:
                # ignore tables we can't fetch (maybe view or absent)
                continue
    return "\n\n".join(schema_snippets)

def run_explain(engine, query):
    """
    Run EXPLAIN FORMAT=JSON on the query. 
    If unsupported or denied, fallback to plain EXPLAIN.
    """
    try:
        with engine.connect() as conn:
            res = conn.execute(text("EXPLAIN FORMAT=JSON " + query))
            row = res.fetchone()
            if row and isinstance(row[0], str):
                try:
                    return json.loads(row[0])  # JSON string
                except json.JSONDecodeError:
                    return {"raw_explain": row[0]}  # fallback raw string
    except SQLAlchemyError as e:
        print(f"EXPLAIN FORMAT=JSON failed: {e}")
        # fallback to plain EXPLAIN
        try:
            with engine.connect() as conn:
                res = conn.execute(text("EXPLAIN " + query))
                rows = res.fetchall()
                if rows:
                    # Convert rows to list of dicts for JSON compatibility
                    return [dict(row._mapping) for row in rows]
        except SQLAlchemyError as e2:
            print(f"Plain EXPLAIN failed: {e2}")
            return None

    return None


def main():
    parser = argparse.ArgumentParser(description="SQL Optimizer (Phase 2) - use .env for DB creds")
    parser.add_argument("query", type=str, help="SQL query to analyze (wrap in quotes)")
    parser.add_argument("--no-db", action="store_true", help="Force no DB use (skip DB even if .env present)")
    args = parser.parse_args()

    sql_query = args.query.strip()
    use_db = has_db_creds() and not args.no_db

    schema_excerpt = None
    explain_json = None

    if use_db:
        print("DB credentials found in .env — attempting to connect to DB for schema and EXPLAIN...")
        try:
            engine = create_db_engine()
            # get list of referenced tables from query
            tables = extract_table_names_from_query(sql_query)
            if not tables:
                # fallback: inspect all tables (but limit to reasonable number)
                insp = inspect(engine)
                tables = insp.get_table_names()[:10]  # limit to 10 for speed
            schema_excerpt = fetch_schema_for_tables(engine, tables)
            explain_json = run_explain(engine, sql_query)
            if explain_json:
                print("EXPLAIN obtained from DB.")
            else:
                print("Could not run EXPLAIN (query may be invalid or permission denied).")
        except Exception as e:
            print(f"Warning: DB connection failed or schema fetch error: {e}")
            use_db = False
            schema_excerpt = None
            explain_json = None
    else:
        print("No DB credentials found in environment or --no-db used — will run AI analysis without DB context.")

    
    # Build prompt payload and call Gemini
    prompt_text = build_prompt_payload(sql_query, schema_excerpt, explain_json)
    ai_result = query_gemini_and_parse(prompt_text)

    # Display results (structured)
    print("\n" + "="*50)
    print("Optimization Results:")
    print("="*50)
    print(f"Original Query:\n{sql_query}\n")
    if isinstance(ai_result, dict) and "error" in ai_result:
        print("Error from AI:", ai_result["error"])
        if "raw" in ai_result:
            print("\nRaw AI Response:\n", ai_result["raw"])
        if "details" in ai_result:
            print("Details:", ai_result["details"])
        return

    # print returned JSON keys safely
    print("Optimized Query:")
    print(ai_result.get("optimized_query", "N/A"))
    print("\nExplanation:")
    print(ai_result.get("explanation", "N/A"))
    print("\nKey Differences:")
    print(ai_result.get("difference", "N/A"))
    print("\nRecommendations:")
    for rec in ai_result.get("recommendations", []):
        print(f"- {rec}")
    print("\nIndex Recommendations:")
    for idx in ai_result.get("index_recommendations", []):
        print(f"- {idx}")
    print("\nAssumptions:")
    for a in ai_result.get("assumptions", []):
        print(f"- {a}")
    print("\nConfidence:", ai_result.get("confidence", "N/A"))
    print("\nNotes:", ai_result.get("notes", "N/A"))
    if "execution_plan" in ai_result:
        print("\nExecution Plan Summary (from AI):")
        print(ai_result.get("execution_plan"))
    print("="*50)


if __name__ == "__main__":
    main()