from uuid import uuid4
from .coding_graph import coding_agent_graph
from .state import AgentState


class AgentRunner:

    def __init__(self):
        self.project_id = str(uuid4())

    def _build_state(self, prompt: str, project_id: str | None = None) -> AgentState:
        """Build the initial AgentState for coding_agent_graph."""
        
        return {
            "prompt": prompt,
            "project_id": project_id or str(uuid4()),
            "generated_code": "",
            "file_path": "",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "text": prompt,
                        }
                    ],
                }
            ],
            "status": "running",
            "output": "",
            "error": "",
            "retries": 0,
        }

    def run(self, prompt: str, project_id: str | None = None):
        state = self._build_state(prompt, project_id)
        return coding_agent_graph.invoke(state)

    def stream(self, prompt: str, project_id: str | None = None):
        state = self._build_state(prompt, project_id)
        return coding_agent_graph.stream(state)