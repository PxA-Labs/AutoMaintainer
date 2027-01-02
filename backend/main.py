from fastapi import (
    Depends,
    FastAPI,
    WebSocket,
    WebSocketDisconnect,
    BackgroundTasks,
    HTTPException,
    Header,
)
from pydantic import BaseModel
from github import Github, InputGitAuthor
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from agents import run_agent_loop
import asyncio
import hmac
import json
import uuid
import httpx
import os
import sys
import platform
import subprocess
import re
import logging
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)

AUTOMAINTAINER_API_KEY = os.getenv("AUTOMAINTAINER_API_KEY", "")


async def require_auth(authorization: Optional[str] = Header(None)):
    """Reject requests when AUTOMAINTAINER_API_KEY is set and the caller
    doesn't send a matching Bearer token."""
    if not AUTOMAINTAINER_API_KEY:
        return  # auth not configured — open (legacy behavior)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(token, AUTOMAINTAINER_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API key")


from pathlib import Path

GIT_AUTHOR_NAME = os.getenv("GIT_AUTHOR_NAME", "Archit Mittal")
GIT_AUTHOR_EMAIL = os.getenv("GIT_AUTHOR_EMAIL", "work.architmittal@gmail.com")
git_author = InputGitAuthor(name=GIT_AUTHOR_NAME, email=GIT_AUTHOR_EMAIL)


def get_safe_repo_dir(repo_name: str) -> Path:
    base_tmp = Path("/tmp").resolve()
    clean_name = repo_name.replace("/", "_").replace("\\", "_")
    if ".." in clean_name:
        raise HTTPException(status_code=400, detail="Invalid repository name")
    repo_dir = (base_tmp / clean_name).resolve()
    if not repo_dir.is_relative_to(base_tmp) or repo_dir == base_tmp:
        raise HTTPException(status_code=400, detail="Invalid repository name")
    return repo_dir


def get_safe_target_path(repo_dir: Path, file_path: str) -> Path:
    clean_path = file_path.lstrip("/").lstrip("\\")
    if ".." in clean_path.replace("\\", "/").split("/"):
        raise HTTPException(status_code=400, detail="Path traversal not allowed")
    target_path = (repo_dir / clean_path).resolve()
    if not target_path.is_relative_to(repo_dir):
        raise HTTPException(status_code=403, detail="Invalid file path")
    return target_path


gitnexus_process = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    # SEC-AM-004: fail fast if Supabase service key leaks into client env vars
    for var in os.environ:
        if var.startswith("NEXT_PUBLIC_") and "SUPABASE" in var and "SERVICE" in var.upper():
            raise RuntimeError(
                f"FATAL: {var} exposes the Supabase service key to the browser. "
                "Remove the NEXT_PUBLIC_ prefix — this key must stay server-side."
            )
    if not AUTOMAINTAINER_API_KEY:
        logger.warning(
            "AUTOMAINTAINER_API_KEY not set — all endpoints are open. "
            "Set it to require Bearer auth."
        )

    global gitnexus_process
    # Start the GitNexus MCP server in the background
    try:
        import platform

        cmd = (
            ["gitnexus.cmd", "serve"]
            if platform.system() == "Windows"
            else ["gitnexus", "serve"]
        )
        gitnexus_process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print("GitNexus server started on port 4747")
    except Exception as e:
        print(f"Failed to start GitNexus: {e}")

    # Check Supabase connection on startup
    from agents import supabase

    if supabase:
        try:
            await asyncio.to_thread(
                lambda: supabase.table("runs").select("id").limit(1).execute()
            )
            print("Supabase connection established successfully.")
        except Exception as e:
            logger.critical(
                f"CRITICAL WARNING: Supabase connection failed on startup. "
                f"The database might be paused, unreachable, or undergoing maintenance. "
                f"Error: {e}"
            )
    else:
        logger.warning("Supabase is not configured. Persistence will be disabled.")

    yield

    if gitnexus_process:
        gitnexus_process.terminate()
        print("GitNexus server stopped")


app = FastAPI(title="AutoMaintainer Backend", lifespan=lifespan)

# Allow the Next.js frontend to connect to this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/healthz/supabase")
async def healthz_supabase():
    from agents import supabase

    if not supabase:
        raise HTTPException(
            status_code=503,
            detail="Supabase is not configured. Please check environment variables.",
        )
    try:
        await asyncio.to_thread(
            lambda: supabase.table("runs").select("id").limit(1).execute()
        )
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        logger.error(f"Supabase connection check failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=503,
            detail="Supabase connection failed (database may be paused or unreachable)",
        )


class StartRequest(BaseModel):
    repo_name: str
    target_issue: Optional[int] = None


class FileUpdateRequest(BaseModel):
    file_path: str
    content: str
    commit_message: Optional[str] = None


class FileCreateRequest(BaseModel):
    file_path: str
    content: str = ""
    is_dir: bool = False
    commit_message: Optional[str] = None


active_task: Optional[asyncio.Task] = None


@app.post("/start", dependencies=[Depends(require_auth)])
async def start_agents(req: StartRequest):
    global active_task
    if active_task and not active_task.done():
        return {"status": "already_running"}
    run_id = str(uuid.uuid4())
    active_task = asyncio.create_task(
        run_agent_loop(req.repo_name, req.target_issue, run_id)
    )
    return {"status": "started", "run_id": run_id}


@app.post("/repo/{repo_name:path}/file", dependencies=[Depends(require_auth)])
async def update_repo_file(repo_name: str, payload: FileUpdateRequest):
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise HTTPException(status_code=401, detail="GitHub token not configured")
    gh = Github(token)
    try:
        repo = gh.get_repo(repo_name)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Repository not found: {e}")
    try:
        file = repo.get_contents(payload.file_path)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"File not found in repo: {e}")
    message = (
        payload.commit_message or f"Update {payload.file_path} via AutoMaintainer IDE"
    )
    try:
        repo.update_file(
            file.path,
            message,
            payload.content,
            file.sha,
            author=git_author,
            committer=git_author,
        )

        # Write to local clone so the IDE doesn't show stale reads
        repo_dir = get_safe_repo_dir(repo_name)
        if repo_dir.exists():
            target_path = get_safe_target_path(repo_dir, payload.file_path)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(payload.content, encoding="utf-8")

    except Exception as e:
        logger.exception("Failed to update file")
        raise HTTPException(status_code=500, detail="Failed to update file")
    return {"status": "updated", "message": message}


@app.post("/repo/{repo_name:path}/file/create", dependencies=[Depends(require_auth)])
async def create_repo_file(repo_name: str, payload: FileCreateRequest):
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise HTTPException(status_code=401, detail="GitHub token not configured")
    gh = Github(token)
    try:
        repo = gh.get_repo(repo_name)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Repository not found: {e}")

    message = (
        payload.commit_message or f"Create {payload.file_path} via AutoMaintainer IDE"
    )

    actual_path = payload.file_path
    actual_content = payload.content
    if payload.is_dir:
        actual_path = f"{payload.file_path.rstrip('/')}/.gitkeep"
        actual_content = ""

    try:
        repo.create_file(
            actual_path,
            message,
            actual_content,
            author=git_author,
            committer=git_author,
        )

        # Write to local clone
        repo_dir = get_safe_repo_dir(repo_name)
        if repo_dir.exists():
            target_path = get_safe_target_path(repo_dir, actual_path)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(actual_content, encoding="utf-8")

    except Exception as e:
        logger.exception("Failed to create file")
        raise HTTPException(status_code=500, detail="Failed to create file")
    return {"status": "created", "message": message}


@app.delete("/repo/{repo_name:path}/file", dependencies=[Depends(require_auth)])
async def delete_repo_file(repo_name: str, file_path: str):
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise HTTPException(status_code=401, detail="GitHub token not configured")
    gh = Github(token)
    try:
        repo = gh.get_repo(repo_name)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Repository not found: {e}")

    try:
        file = repo.get_contents(file_path)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"File not found in repo: {e}")

    if isinstance(file, list):
        raise HTTPException(
            status_code=400,
            detail="Directories cannot be deleted directly via this endpoint.",
        )

    message = f"Delete {file_path} via AutoMaintainer IDE"
    try:
        repo.delete_file(
            file.path,
            message,
            file.sha,
            author=git_author,
            committer=git_author,
        )

        # Local delete
        import shutil

        repo_dir = get_safe_repo_dir(repo_name)
        if repo_dir.exists():
            target_path = get_safe_target_path(repo_dir, file_path)
            if target_path.exists():
                if target_path.is_file():
                    target_path.unlink()
                elif target_path.is_dir():
                    shutil.rmtree(target_path)
    except Exception as e:
        logger.exception("Failed to delete file")
        raise HTTPException(status_code=500, detail="Failed to delete file")
    return {"status": "deleted", "message": message}


@app.post("/stop", dependencies=[Depends(require_auth)])
async def stop_agents():
    global active_task
    if active_task and not active_task.done():
        active_task.cancel()
        try:
            await active_task
        except asyncio.CancelledError:
            pass
        active_task = None
        return {"status": "stopped"}
    return {"status": "not_running"}


# SEC-AM-001: terminal endpoint removed — it gave unauthenticated RCE via pty.fork().


@app.get("/repo/{repo_name:path}/tree", dependencies=[Depends(require_auth)])
def get_repo_tree(repo_name: str):
    repo_dir = get_safe_repo_dir(repo_name)

    if not os.path.exists(repo_dir):
        raise HTTPException(
            status_code=404,
            detail="Repository not cloned yet. Start an agent loop first.",
        )

    ignored_dirs = {
        ".git",
        "node_modules",
        "__pycache__",
        "venv",
        "env",
        "build",
        "dist",
    }

    def build_tree(path):
        tree = []
        try:
            for item in os.listdir(path):
                if item in ignored_dirs:
                    continue
                item_path = os.path.join(path, item)

                # Prevent symlink loops
                if os.path.islink(item_path):
                    continue

                is_dir = os.path.isdir(item_path)
                node = {
                    "name": item,
                    "path": Path(item_path).relative_to(repo_dir).as_posix(),
                    "type": "directory" if is_dir else "file",
                }
                if is_dir:
                    node["children"] = build_tree(item_path)
                tree.append(node)
        except (OSError, PermissionError) as e:
            logger.warning(f"Error accessing path {path}: {e}")
            raise HTTPException(status_code=500, detail=f"Error accessing file system")

        # Sort directories first, then files
        tree.sort(key=lambda x: (x["type"] != "directory", x["name"].lower()))
        return tree

    return {"name": repo_name, "type": "directory", "children": build_tree(repo_dir)}


@app.get("/repo/{repo_name:path}/search", dependencies=[Depends(require_auth)])
def search_repo(repo_name: str, q: str):
    repo_dir = get_safe_repo_dir(repo_name)

    if not repo_dir.exists():
        raise HTTPException(status_code=404, detail="Repo not found locally")

    ignored_dirs = {
        ".git",
        "node_modules",
        "__pycache__",
        "venv",
        "env",
        "build",
        "dist",
        ".next",
    }
    results = []

    try:
        for root, dirs, files in os.walk(repo_dir):
            dirs[:] = [
                d
                for d in dirs
                if d not in ignored_dirs and not os.path.islink(os.path.join(root, d))
            ]
            for file in files:
                file_path = os.path.join(root, file)
                if os.path.islink(file_path):
                    continue
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        for i, line in enumerate(f):
                            if q.lower() in line.lower():
                                rel_path = (
                                    Path(file_path).relative_to(repo_dir).as_posix()
                                )
                                results.append(
                                    {
                                        "file": rel_path,
                                        "line_number": i + 1,
                                        "snippet": line.strip()[:200],
                                    }
                                )
                except UnicodeDecodeError:
                    pass
                except Exception:
                    pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {"query": q, "results": results[:100]}


@app.get("/repo/{repo_name:path}/file", dependencies=[Depends(require_auth)])
def get_repo_file(repo_name: str, file_path: str):
    repo_dir = get_safe_repo_dir(repo_name)
    target_path = get_safe_target_path(repo_dir, file_path)

    import os, stat

    try:
        fd = os.open(target_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise HTTPException(status_code=404, detail="File not found")

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise HTTPException(status_code=404, detail="File not found")

        with os.fdopen(fd, "r", encoding="utf-8") as f:
            content = f.read()
        return {"content": content}
    except UnicodeDecodeError:
        raise HTTPException(status_code=415, detail="Cannot read binary file")
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to read file {target_path}: {e}")
        raise HTTPException(
            status_code=500, detail="An internal error occurred while reading the file"
        )
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


# Serve the static Next.js frontend if the out directory exists
if os.path.exists("../dashboard/out"):
    app.mount(
        "/", StaticFiles(directory="../dashboard/out", html=True), name="dashboard"
    )
elif os.path.exists("dashboard/out"):  # In docker container
    app.mount("/", StaticFiles(directory="dashboard/out", html=True), name="dashboard")
