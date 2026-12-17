from langgraph.graph import StateGraph, START, END
from .state import AgentState
from .nodes import (
    coding_agent_llm,
    coding_agent_tools,
    route_coding_agent,
)


graph = StateGraph(AgentState)

graph.add_node(
    "coding_agent_llm",
    coding_agent_llm
)

graph.add_node(
    "coding_agent_tools",
    coding_agent_tools
)


graph.add_edge(
    START,
    "coding_agent_llm"
)


graph.add_conditional_edges(
    "coding_agent_llm",
    route_coding_agent,
    {
        "tools": "coding_agent_tools",
        "done": END,
    }
)


graph.add_conditional_edges(
    "coding_agent_tools",
    route_coding_agent,
    {
        "tools": "coding_agent_llm",
        "done": END,
    }
)


coding_agent_graph = graph.compile()