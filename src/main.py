import argparse
from gemini_client import get_optimized_query

def display_results(user_query: str, result: dict):
    print("\n" + "=" * 50)
    print("Optimization Results:")
    print("=" * 50)

    if "error" in result:
        print(f"Error: {result['error']}")
        if "raw_response" in result:
            print("\nRaw AI Response:\n", result["raw_response"])
        return

    print(f"Original Query:\n{user_query}\n")
    print("Optimized Query:\n", result.get("optimized_query", "N/A"))
    print("\nExplanation:\n", result.get("explanation", "N/A"))
    print("\nKey Differences:\n", result.get("difference", "N/A"))
    print("\nRecommendations:")
    for rec in result.get("recommendations", []):
        print(f"- {rec}")
    print("\nIndex Recommendations:")
    for idx in result.get("index_recommendations", []):
        print(f"- {idx}")
    print("\nAssumptions:")
    for asm in result.get("assumptions", []):
        print(f"- {asm}")
    print("\nConfidence:", result.get("confidence", "N/A"))
    print("\nNotes:", result.get("notes", "N/A"))
    print("=" * 50)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Optimize MySQL queries using Gemini API")
    parser.add_argument("query", type=str, help="The SQL query to optimize")
    args = parser.parse_args()

    print("Sending your query to Gemini for analysis...")
    result = get_optimized_query(args.query)
    display_results(args.query, result)
