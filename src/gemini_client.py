import os
import json
import re
from dotenv import load_dotenv
from typing import Dict, Any, List, Optional
import google.generativeai as genai


load_dotenv()

# Initialize Gemini API
if "GOOGLE_API_KEY" not in os.environ:
    raise ValueError("GOOGLE_API_KEY environment variable not set. Please check your .env file.")
genai.configure(api_key=os.environ["GOOGLE_API_KEY"])

# System prompt – reusable
SYSTEM_PROMPT = """
You are an expert MySQL SQL query performance consultant. 
Be conservative, factual, and return only valid JSON (no extra text, no markdown). 

Analyze the SQL query and return JSON with these fields:
{
  "explanation": "short plain-language reason(s) why the query may be slow or inefficient",
  "recommendations": ["array of actionable suggestions"],
  "optimized_query": "safe rewritten SQL query if guaranteed; otherwise return the original query",
  "difference": "concise summary of improvements or 'no safe rewrite applied'",
  "index_recommendations": ["array of CREATE INDEX suggestions"],
  "assumptions": ["explicit assumptions made due to missing schema/stats"],
  "confidence": "low|medium|high",
  "notes": "caveats, validation steps, or how to confirm improvements",
  "execution_plan": "optional - summary of EXPLAIN output if available"
}

**Strict Rules:**
1. If schema info is missing, never contradict yourself.  
   - If you recommend an index, assume it does not exist.  
   - If you assume an index exists, do not recommend adding it.  
2. Do not remove or assume which columns the user needs.  
   - If SELECT * is used, do not rewrite it — just recommend column pruning.  
3. Only rewrite queries when 100 percent safe. Otherwise, keep the original.  
4. Default confidence = "low" unless schema or EXPLAIN output is provided.  
5. Always list explicit assumptions (e.g., table is large, column type).  
6. Keep explanations concise (1 to 3 sentences).
"""

# Initialize model once
MODEL = genai.GenerativeModel("gemini-1.5-flash", system_instruction=SYSTEM_PROMPT)

def clean_json(raw: str) -> str:
    """Cleans Gemini's response to extract valid JSON."""
    # Remove triple-backtick wrappers
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
    # Remove leading "json" or "JSON" tokens
    if cleaned.lower().startswith("json"):
        cleaned = cleaned[4:].strip()
    return cleaned

def extract_table_names_from_query(query: str) -> List[str]:
    """
    Very simple extractor for table names appearing after FROM or JOIN.
    Not perfect, but works for most straightforward queries.
    """
    q = query
    # remove subqueries inside parentheses to reduce false matches
    q = re.sub(r"\([^\)]*\)", " ", q)
    tokens = re.findall(r"(?:from|join)\s+([`\"\[]?)([A-Za-z0-9_\.]+)\1", q, flags=re.IGNORECASE)
    tables = []
    for t in tokens:
        name = t[1]
        # if it's schema.table, take last part
        if "." in name:
            name = name.split(".")[-1]
        tables.append(name)
    # dedupe preserving order
    seen = set()
    result = []
    for t in tables:
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result

def build_prompt_payload(query: str, schema_excerpt: Optional[str], explain_json: Optional[Dict[str, Any]]) -> str:
    """
    Build the user prompt (string) that includes query, schema excerpt and explain JSON if available.
    """
    parts = ["Analyze the following SQL query and return only valid JSON following the schema defined by the system instruction.\n"]
    parts.append("SQL Query:\n")
    parts.append(query.strip() + "\n\n")
    if schema_excerpt:
        parts.append("Schema excerpt (relevant CREATE TABLE statements):\n")
        parts.append(schema_excerpt.strip() + "\n\n")
    else:
        parts.append("Schema excerpt: (none provided)\n\n")

    if explain_json:
        parts.append("EXPLAIN (FORMAT=JSON) output:\n")
        # keep it compact but valid JSON string
        parts.append(json.dumps(explain_json, ensure_ascii=False) + "\n\n")
    else:
        parts.append("EXPLAIN: (not available)\n\n")

    parts.append("Remember: be conservative; do not remove required columns; recommend indexes rather than apply them. If you cannot safely rewrite the query, return the original query verbatim and set confidence appropriately.\n")
    return "\n".join(parts)


def query_gemini_and_parse(prompt_text: str) -> Dict[str, Any]:
    """
    Call Gemini and parse the returned JSON. Returns dict or error dict.
    """
    try:
        resp = MODEL.generate_content(prompt_text)
        raw = resp.text or ""
        cleaned = clean_json(raw)
        # Try to locate the first JSON object in the cleaned text
        # If the model returned extra text, attempt to extract {...}
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            json_str = cleaned[start:end+1]
        else:
            json_str = cleaned

        payload = json.loads(json_str)
        return payload
    except json.JSONDecodeError as jde:
        return {"error": "Failed to parse JSON from AI response", "raw": raw, "details": str(jde)}
    except Exception as e:
        return {"error": f"AI request failed: {e}"}
