from fastapi import APIRouter
from agents.runner import AgentRunner

router = APIRouter()
runner = AgentRunner()

@router.post("/generate")
def generate(payload: dict):
    result = runner.run(
        prompt=payload["prompt"],
        project_id=payload.get("project_id"),
    )

    return {
        "project_id": result["project_id"],
        "status": result["status"],
        "file_path": result.get("file_path", ""),
        "generated_code": result.get("generated_code", ""),
        "output": result.get("output", ""),
        "error": result.get("error", ""),
        "retries": result.get("retries", 0),
    }