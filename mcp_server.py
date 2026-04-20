"""
MCP server for personal RAG — stdio transport for Claude Desktop.

Add to ~/Library/Application Support/Claude/claude_desktop_config.json:

  "mcpServers": {
    "personal-rag": {
      "command": "/Volumes/D/personal-rag/rag_env/bin/python",
      "args": ["/Volumes/D/personal-rag/mcp_server.py"],
      "env": { "PYTHONPATH": "/Volumes/D/personal-rag" }
    }
  }

Usage: "search my previous chats for <query>"
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent))

from mcp.server.fastmcp import FastMCP
from retrieval.search import search

mcp = FastMCP("personal-rag")


@mcp.tool()
def search_chats(query: str) -> str:
    """
    Search your personal chat history (Claude + Perplexity conversations)
    using semantic + keyword retrieval with reranking.

    Only call this tool when the user explicitly says something like
    'search my previous chats for ...', 'find in my chat history ...',
    or 'look up in my past conversations ...'.

    Args:
        query: The topic or question to search for in past conversations.

    Returns:
        A summary of relevant past conversations plus source metadata.
    """
    try:
        result = search(query)
    except Exception as e:
        return f"Search failed: {e}"

    summary = result.get("summary", "No summary generated.")
    chunks  = result.get("chunks", [])

    if not chunks:
        return "No relevant conversations found."

    sources = []
    seen = set()
    for c in chunks:
        key = c.get("chunk_hash")
        if key in seen:
            continue
        seen.add(key)
        title  = c.get("title", "untitled")
        source = c.get("source", "")
        url    = c.get("url", "")
        score  = c.get("score", 0)
        sources.append(f"- [{source}] {title} (score: {score:.2f}){' — ' + url if url else ''}")

    sources_block = "\n".join(sources)
    return f"{summary}\n\n---\nSources ({len(seen)} conversations):\n{sources_block}"


if __name__ == "__main__":
    mcp.run()
