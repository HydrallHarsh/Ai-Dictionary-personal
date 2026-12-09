from pathlib import Path

from groq import RateLimitError
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from langgraph_bot.agentschema.stateschema import State
from langgraph_bot.nodes.anode.agentnode import description_agent_node
from langgraph_bot.nodes.tnode.description_tool_node import (
    pdf_parsing_node,
    tavily_node,
)

desc = StateGraph(state_schema=State)
# desc.set_entry_point(START)
# Allow one full token quota window after the SDK exhausts its retries.
desc.add_node(
    "description_agent",
    description_agent_node,
    retry_policy=RetryPolicy(
        initial_interval=60.0, max_attempts=2, retry_on=RateLimitError
    ),
)
# desc.add_node("arxiv_node", arxiv_node) # Need to remove this right now due to arxiv api "Rate Exceeded" error (Not our error but arxiv's). We can add it back once the issue is resolved.
desc.add_node("parser_tool", pdf_parsing_node)
desc.add_node("tavily_tool", tavily_node)


# desc.set_entry_point(START)
desc.add_edge(START, "parser_tool")  # directly to parser tool, skipping arxiv for now.
# desc.add_edge("arxiv_node", "parser_tool")
desc.add_edge("parser_tool", "tavily_tool")
desc.add_edge("tavily_tool", "description_agent")
desc.add_edge("description_agent", END)
g = desc.compile()


def write_description_graph_png() -> Path:
    """
    Write the compiled graph diagram to `langgraph_bot/agent_flow_diagrams/description.png`.

    - Ensures the output directory exists
    - Avoids filesystem side-effects at import time (caller opts in)
    """
    out_dir = Path(__file__).resolve().parents[1] / "agent_flow_diagrams"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "description.png"

    g.get_graph().draw_mermaid_png(output_file_path=str(out_path))
    return out_path
