import asyncio
import os

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_ollama import ChatOllama
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from agent.tool import (
    get_n_random_words,
    get_n_random_words_by_difficulty_level,
    translate_words,
)

load_dotenv()

# The agent model must support tool calling in Ollama.
AGENT_MODEL = os.getenv("AGENT_MODEL", "qwen3:8b")
# Path to the built clanki MCP server (build/index.js). Leave unset to run without Anki.
CLANKI_JS = os.getenv("CLANKI_JS")

LOCAL_TOOLS = [
    get_n_random_words,
    get_n_random_words_by_difficulty_level,
    translate_words,
]

SYSTEM_PROMPT = """
You are a helpful language learning assistant. Use the tools you have been given.

The user is going to give you a command. Work out:
1. Which source language the user wants words from.
2. How many words they want.
3. Whether they want words of a specific difficulty (beginner, intermediate or advanced) or just random words.
4. Whether they want these words translated into a target language.
5. Whether they want to add these words to an Anki deck. Call `create-deck` before `create-card`.

Rules:
- Call one tool at a time and wait for its result before deciding the next step.
- Only ever translate the exact words returned by the word tool. Never invent or replace words.

Example workflows:
- "Get 20 random words in Spanish."
  -> get_n_random_words
- "Get 10 hard words in German."
  -> get_n_random_words_by_difficulty_level (advanced)
- "Get 20 easy words in Spanish, translate them to English, and create a new Anki deck called Spanish::Easy."
  -> get_n_random_words_by_difficulty_level (beginner) -> translate_words -> create-deck -> create-card
"""


async def load_tools():
    """Local tools, plus the clanki MCP tools when CLANKI_JS points to a built server."""
    if not CLANKI_JS or not os.path.exists(CLANKI_JS):
        print("CLANKI_JS not set or not found: running without Anki tools.")
        return LOCAL_TOOLS

    client = MultiServerMCPClient(
        {
            "clanki": {
                "command": "node",
                "args": [CLANKI_JS],
                "transport": "stdio",
            }
        }
    )
    mcp_tools = await client.get_tools()
    return [*LOCAL_TOOLS, *mcp_tools]


async def build_graph():
    tools = await load_tools()
    llm_with_tools = ChatOllama(model=AGENT_MODEL, temperature=0.7, reasoning=True).bind_tools(tools)

    def assistant(state: MessagesState):
        response = llm_with_tools.invoke([SystemMessage(content=SYSTEM_PROMPT)] + state["messages"])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("assistant", assistant)
    builder.add_node("tools", ToolNode(tools))

    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")

    return builder.compile()


async def main():
    graph = await build_graph()

    user_prompt = "Please get 10 easy words in Spanish and translate them to English."
    result = await graph.ainvoke({"messages": [HumanMessage(content=user_prompt)]})

    print(f"Final message: {result['messages'][-1].content}")


if __name__ == "__main__":
    asyncio.run(main())
