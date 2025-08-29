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
  "notes": "caveats, validation steps, or how to confirm improvements"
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
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
    if cleaned.lower().startswith("json"):
        cleaned = cleaned[4:].strip()
    return cleaned

def get_optimized_query(query: str) -> dict:
    """Send SQL query to Gemini API and return structured JSON."""
    try:
        response = MODEL.generate_content(query)
        json_string = clean_json(response.text or "")
        return json.loads(json_string)
    except json.JSONDecodeError as e:
        return {"error": "Failed to parse JSON", "raw_response": response.text, "details": str(e)}
    except Exception as e:
        return {"error": f"Unexpected error: {e}"}
