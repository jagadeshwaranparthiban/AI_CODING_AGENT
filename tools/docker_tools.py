import os
import socket
from pathlib import Path
import docker
from agents.exceptions import CodeExecutionError
from agents.logger import logger
from .workspace import get_workspace, resolve_workspace_path

EXECUTION_TIMEOUT = 10  # seconds
MEMORY_LIMIT = "512m"  # 512 MB
NANO_CPUS = 1_000_000_000  # 1 CPU
PIDS_LIMIT = 64  # Limit the number of processes in the container
MAX_OUTPUT_BYTES = 1024 * 1024  # 1 MB

def get_docker_client():
    try:
        client = docker.from_env()
        return client
    except docker.errors.DockerException as e:
        logger.exception("Failed to connect to Docker")
        raise CodeExecutionError(
            "Failed to connect to Docker. Ensure Docker is installed and running."
        ) from e


def resolve_host_workspace(client, workspace: Path, project_id: str) -> str:
    """Resolve the host path for a workspace when running inside Docker."""

    host_root = os.getenv("HOST_WORKSPACES_DIR")
    
    if host_root:
        sep = "/" if "/" in host_root else "\\"
        return f"{host_root.rstrip('/\\')}{sep}{project_id}"

    if Path("/.dockerenv").exists():
        container_id = os.getenv("HOSTNAME") or socket.gethostname()
        try:
            self_container = client.containers.get(container_id)

            for mount in self_container.attrs.get("Mounts", []):
                dest = mount.get("Destination", "")
                source = mount.get("Source", "")

                if dest and source and workspace.is_relative_to(Path(dest)):
                    rel = workspace.relative_to(Path(dest)).as_posix()
                    sep = "/" if source.startswith("/") else "\\"
                    if rel == ".":
                        return source
                    return f"{source.rstrip('/\\')}{sep}{rel.replace('/', sep)}"

        except Exception as e:
            logger.warning("Could not inspect container mounts for %s: %s", container_id, e)

    return str(workspace)


def run_python(project_id: str, file_path: str):

    workspace = get_workspace(project_id)
    file_path = resolve_workspace_path(project_id, file_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"Python file does not exist: {file_path}"
        )

    if not file_path.is_file():
        raise ValueError(
            f"Path is not a file: {file_path}"
        )

    if file_path.suffix != ".py":
        raise ValueError(
            "run_python only supports Python files."
        )

    relative_path = file_path.relative_to(workspace)
    container_relative_path = relative_path.as_posix()
    container_file_path = f"/workspace/{container_relative_path}"

    client = get_docker_client()
    host_workspace = resolve_host_workspace(client, workspace, project_id)
    container = None

    try:
        container = client.containers.run(
            image="python:3.12",
            command=["python", str(container_file_path)],
            volumes={
                host_workspace: {
                    "bind": "/workspace",
                    "mode": "rw"
                }
            },
            working_dir="/workspace",
            mem_limit=MEMORY_LIMIT,
            nano_cpus=NANO_CPUS,
            pids_limit=PIDS_LIMIT,
            detach=True,
            remove=False,
            network_disabled=True
        )

        try:
            result = container.wait(
                timeout=EXECUTION_TIMEOUT
            )

        except Exception:
            try:
                container.kill()
            except docker.errors.NotFound:
                pass

            return {
                "success": False,
                "exit_code": None,
                "output": "",
                "output_truncated": False,
                "error_type": "timeout",
                "error": (
                    f"Execution timed out after "
                    f"{EXECUTION_TIMEOUT} seconds."
                ),
            }

        logs = container.logs().decode(
            "utf-8",
            errors="replace"
        )

        log_bytes = logs.encode("utf-8")

        if len(log_bytes) > MAX_OUTPUT_BYTES:
            logs = (
                log_bytes[:MAX_OUTPUT_BYTES]
                .decode("utf-8", errors="ignore")
            )
            output_truncated = True
        else:
            output_truncated = False

        exit_code = result.get(
            "StatusCode",
            -1
        )

        if output_truncated:
            return {
                "success": False,
                "exit_code": exit_code,
                "output": logs,
                "output_truncated": True,
                "error_type": "output_limit",
                "error": (
                    f"Execution exceeded the "
                    f"{MAX_OUTPUT_BYTES // (1024 * 1024)} MB "
                    f"output limit."
                ),
            }

        if exit_code == 0:
            return {
                "success": True,
                "exit_code": exit_code,
                "output": logs,
                "output_truncated": False,
                "error_type": None,
                "error": None,
            }

        if exit_code == 137:
            return {
                "success": False,
                "exit_code": exit_code,
                "output": logs,
                "output_truncated": False,
                "error_type": "resource_limit",
                "error": (
                    "Execution failed because the container "
                    "terminated the process, possibly due to "
                    "a configured resource limit."
                ),
            }

        return {
            "success": False,
            "exit_code": exit_code,
            "output": logs,
            "output_truncated": False,
            "error_type": "runtime_error",
            "error": logs,
        }

    finally:
        if container:
            try:
                container.remove(force=True)
            except docker.errors.NotFound:
                pass
            except Exception as e:
                logger.warning(
                    "Failed to remove Docker container: %s",
                    e
                )