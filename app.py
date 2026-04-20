import streamlit as st
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent))

from retrieval.search import search

st.set_page_config(page_title="Personal RAG Chat", layout="wide")

st.title("🧠 Personal Memory RAG")
st.markdown("Semantic search across your past conversations with AI.")

# Sidebar
with st.sidebar:
    st.header("⚙️ Settings")
    show_chunks = st.checkbox("Show raw chunks", value=False)
    top_k_display = st.slider("Results to display", 1, 10, 5)

# Main search interface
query = st.text_input(
    "Ask something about your past conversations:",
    placeholder="e.g., 'how to make an MCP server' or 'good cookies'",
    label_visibility="collapsed"
)

if query:
    with st.spinner("Searching your memory..."):
        search_output = search(query)

    # Display summary
    st.markdown("---")
    st.subheader("📝 Summary")
    st.info(search_output["summary"])

    # Display raw chunks if toggled
    if show_chunks:
        st.markdown("---")
        st.subheader(f"📚 Raw Results ({len(search_output['chunks'])} chunks retrieved)")

        for i, ctx in enumerate(search_output["chunks"][:top_k_display], 1):
            hit = ctx["hit"]
            with st.expander(
                f"[{i}] {hit.get('title', 'Unknown')[:50]} | "
                f"pair {hit.get('pair_index')}/{hit.get('total_pairs')} | "
                f"score: {ctx['score']:.3f}"
            ):
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown("**Q:**")
                    st.text(hit.get('user_text', '')[:400])
                with col2:
                    st.markdown("**A:**")
                    st.text(hit.get('assistant_text', '')[:400])

                if ctx.get("prev"):
                    st.markdown("_Previous turn:_")
                    st.text(ctx['prev'].get('user_text', '')[:200])
                if ctx.get("next"):
                    st.markdown("_Next turn:_")
                    st.text(ctx['next'].get('user_text', '')[:200])

    # Stats
    st.markdown("---")
    st.caption(
        f"✓ Retrieved {len(search_output['chunks'])} chunks | "
        f"Summarized to {len(search_output['summary'])} chars"
    )
else:
    st.markdown("""
    ### How it works
    1. **Search** → Query expansion generates 3 variants
    2. **Retrieve** → 3 vector searches (user, assistant, BM25) fused with RRF
    3. **Rerank** → Cross-encoder scores against original query
    4. **Summarize** → LLM condenses results into coherent summary

    Try searching for topics from your past conversations!
    """)
