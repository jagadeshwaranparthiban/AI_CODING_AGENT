from typing import TypedDict

class AgentState(TypedDict):

    prompt: str
    project_id: str
    output: str
    error: str
    retries: int
    messages: list
    status: str