from .bedrock import ask_structured, ask_llm, ask_with_tools, ask_bedrock_with_tools
from .bedrock_tools import execute_tool
from tools.file_tools import save_code
from tools.docker_tools import run_python
from .schemas import GoalAnalysis, Plan
from .prompts import ANALYZE_PROMPT, PLAN_PROMPT, GENERATE_CODE_PROMPT, FIX_CODE_PROMPT, CODING_AGENT_PROMPT, CODING_AGENT_SYSTEM_PROMPT
from tools.code_utils import clean_code
from .logger import logger
from .decorators import timed
from .validation import validate_initial_state


@timed("Validate State")
def validate_state_node(state):
    validate_initial_state(state)
    logger.info("Initial state validated successfully")
    return state


@timed("Analyze Goal")
def analyze_goal(state):

    prompt = ANALYZE_PROMPT.format(request=state["prompt"])

    result = ask_structured(prompt, GoalAnalysis)
    state["goal"] = result.model_dump()
    state["language"] = result.language
    logger.info("Goal analysis: %s", state["goal"])
    return state


@timed("Plan")
def planner(state):

    prompt = PLAN_PROMPT.format(goal=state["goal"])

    result = ask_structured(prompt, Plan)
    state["plan"] = result.model_dump()
    logger.info(
        "Generated plan with %d steps",
        len(state["plan"]["steps"])
    )
    return state


@timed("Coding Agent")
def coding_agent(state):
    prompt = CODING_AGENT_PROMPT.format(
        project_id=state["project_id"],
        user_prompt=state["prompt"],
        goal=state.get("goal", {}),
        plan=state.get("plan", {}),
    )

    result = ask_with_tools(
        prompt=prompt,
        project_id=state["project_id"],
    )

    state["output"] = result

    logger.info(
        "Coding agent completed for project %s",
        state["project_id"]
    )

    return state


@timed("Coding Agent LLM")
def coding_agent_llm(state):

    response = ask_bedrock_with_tools(
        state["messages"],
        system_prompt=CODING_AGENT_SYSTEM_PROMPT,
    )
    output_message = response["output"]["message"]
    state["messages"].append(output_message)
    stop_reason = response["stopReason"]

    if stop_reason == "end_turn":
        state["status"] = "completed"

        content = output_message.get("content",[])
        text_parts = [
            block["text"]
            for block in content
            if "text" in block
        ]

        state["output"] = "\n".join(text_parts)

    elif stop_reason == "tool_use":
        state["status"] = "running"
    else:
        state["status"] = "failed"
        state["error"] = (
            f"Unexpected stop reason from LLM: "
            f"{stop_reason}"
        )

    return state

@timed("Coding Agent Tools")
def coding_agent_tools(state):
    last_message = state["messages"][-1]
    tool_results = []
    max_retries = 5

    for content_block in last_message.get("content", []):

        if "toolUse" not in content_block:
            continue

        tool_use = content_block["toolUse"]
        tool_name = tool_use["name"]
        tool_use_id = tool_use["toolUseId"]
        tool_input = tool_use["input"]

        logger.info("Tool requested: %s",tool_name)
        logger.info("Tool input: %s",tool_input)

        try:
            result = execute_tool(
                project_id=state["project_id"],
                tool_name=tool_name,
                tool_input=tool_input,
            )

            if tool_name == "write_file":
                written_path = tool_input.get("file_path", "")
                if written_path == "main.py" or not state.get("file_path"):
                    state["file_path"] = written_path
                    state["generated_code"] = tool_input.get("content", "")
            elif tool_name == "run_python" and isinstance(result, dict):
                if result.get("success"):
                    state["error"] = ""
                else:
                    state["error"] = (
                        result.get("error")
                        or result.get("output")
                        or "Execution failed."
                    )
                    state["retries"] = state.get("retries", 0) + 1

            tool_result = {
                "toolUseId": tool_use_id,
                "content": [
                    {
                        "json": {
                            "result": result
                        }
                    }
                ]
            }
        
        except Exception as e:

            logger.exception(
                "Tool execution failed: %s",
                tool_name
            )
            state["error"] = str(e)
            state["retries"] = state.get("retries", 0) + 1

            tool_result = {
                "toolUseId": tool_use_id,
                "content": [
                    {
                        "json": {
                            "error": str(e)
                        }
                    }
                ]
            }

        tool_results.append(
            {
                "toolResult": tool_result
            }
        )

    state["messages"].append(
        {
            "role": "user",
            "content": tool_results
        }
    )

    if state.get("retries", 0) >= max_retries:
        state["status"] = "failed"

    return state


@timed("Generate Code")
def generate_code(state):

    prompt = GENERATE_CODE_PROMPT.format(language=state["goal"]["language"], goal=state["goal"], plan=state["plan"])

    code = ask_llm(prompt)
    state["generated_code"] = clean_code(code)
    logger.info("Generated code with %d characters", len(state["generated_code"]))
    return state
 
@timed("Execute Code")
def execute_code(state):

    project_id = state["project_id"]
    file_path = save_code(project_id,state["generated_code"])

    state["file_path"] = file_path
    logger.info("Saved code to %s", file_path)
    result, logs = run_python(file_path)

    if result["StatusCode"] == 0:
        state["output"] = logs
        state["error"] = ""
        logger.info("Code executed successfully with output: %s", logs)

    else:
        state["output"] = ""
        state["error"] = logs
        logger.error("Code execution failed with error: %s", logs)

    return state

@timed("Fix Code")
def fix_code(state):

    logger.info("Attempting to fix code. Retry: %d", state["retries"]+1)
    prompt = FIX_CODE_PROMPT.format(code=state["generated_code"], error=state["error"])

    fixed = ask_llm(prompt)
    state["generated_code"] = clean_code(fixed)
    state["retries"] += 1
    return state


def route_coding_agent(state):

    if state["status"] == "completed":
        return "done"

    if state["status"] == "failed":
        return "done"

    return "tools"