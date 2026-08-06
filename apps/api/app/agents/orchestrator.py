# app/agents/orchestrator.py
# The ReAct orchestrator: a Gemini model that reasons and calls the SeatAll tools
# in a loop until the plan is done. This REPLACES the fixed node pipeline in
# graph.py — the model now decides which tool to use and when (the agentic part),
# while the tools stay deterministic (the reliable part) and book_reservation
# stays guarded (the safe part).

import os

from langchain.chat_models import init_chat_model
from langgraph.prebuilt import create_react_agent

from app.agents.tools import ALL_TOOLS
from app.agents.prompt import SYSTEM_PROMPT
from app.persistence.checkpoint import checkpointer


def _build_llm():
    return init_chat_model(
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        model_provider="google_vertexai",
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION", "us-central1"),
        temperature=0.3,  # a little warmth in the conversation; tools are deterministic
    )


agent = create_react_agent(
    _build_llm(),
    tools=ALL_TOOLS,
    prompt=SYSTEM_PROMPT,
    checkpointer=checkpointer,
)
