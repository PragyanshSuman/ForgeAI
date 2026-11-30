Decide whether a tool call is needed to answer the user's question. Available tools:
$tools

User question: "$question"

Retrieved excerpt titles: $excerpt_titles

Call a tool only if the answer requires live data, an exact table lookup, a calculation or today's
date. Return {"calls": [{"name": "...", "arguments": {...}}]} with at most 2 calls, or {"calls": []}.
