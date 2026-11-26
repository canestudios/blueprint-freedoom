"""Client for the Unreal MCP server of this project's editor (Epic's ModelContextProtocol plugin).

    python tools/ue_mcp.py start            start a headless editor serving http://127.0.0.1:8000/mcp
    python tools/ue_mcp.py stop             ask that editor to exit
    python tools/ue_mcp.py toolsets         list the toolsets the editor offers
    python tools/ue_mcp.py tools <toolset>  describe a toolset's tools
    python tools/ue_mcp.py call <toolset> <tool> '<json arguments>'
    python tools/ue_mcp.py py <file.py | ->  run editor Python (Epic's `unreal` module) and print its output

The build scripts import `Client` from here.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

URL = os.environ.get("UE_MCP_URL", "http://127.0.0.1:8000/mcp")
ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "BlueprintDoom.uproject"
ENGINE = Path(os.environ.get("UE_ROOT", r"C:\Program Files\Epic Games\UE_5.8"))
# Content/Python/doom_tools.py: UE 5.8's own toolsets run Python only in a sandbox without `unreal`.
PYTHON_TOOLSET = "doom_tools.PythonTools"


class McpError(RuntimeError):
    pass


class Client:
    def __init__(self, url: str = URL, timeout: float = 600.0) -> None:
        self.url, self.timeout = url, timeout
        self.session: str | None = None
        self.next_id = 1

    def post(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(self.url, json.dumps(payload).encode(), headers, method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            self.session = response.headers.get("Mcp-Session-Id") or self.session
            if "id" not in payload:
                return None
            body = response.read().decode("utf-8", errors="replace")
            if "text/event-stream" not in response.headers.get("Content-Type", ""):
                return json.loads(body)
            # Server-sent events: the answer is the message carrying this request's id.
            for block in body.replace("\r\n", "\n").split("\n\n"):
                data = "\n".join(line[5:].lstrip(" ") for line in block.split("\n") if line.startswith("data:"))
                if data:
                    message = json.loads(data)
                    if isinstance(message, dict) and message.get("id") == payload["id"]:
                        return message
            raise McpError("no response in the event stream")

    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            payload["params"] = params
        message = self.post(payload)
        if not isinstance(message, dict):
            raise McpError(f"{method}: not a JSON-RPC message")
        if "error" in message:
            raise McpError(json.dumps(message["error"]))
        return message.get("result")

    def initialize(self) -> Any:
        result = self.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "blueprint-freedoom", "version": "0.1.0"},
            },
        )
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Call one of the server's own tools; returns its text, raises on a tool error."""
        if self.session is None:
            self.initialize()
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        text = "".join(part.get("text", "") for part in result.get("content", []))
        if result.get("isError"):
            raise McpError(text)
        return text

    def call(self, toolset: str, tool: str, **arguments: Any) -> Any:
        """Call a toolset's tool; returns its decoded value."""
        text = self.tool("call_tool", {"toolset_name": toolset, "tool_name": tool, "arguments": arguments})
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
            return text
        if isinstance(decoded, dict) and set(decoded) == {"returnValue"}:
            decoded = decoded["returnValue"]
        return decoded

    def python(self, code: str) -> Any:
        """Run editor Python (the `unreal` module); returns what the tool reports."""
        return self.call(PYTHON_TOOLSET, "execute_python", code=code)


def is_up() -> bool:
    try:
        Client(timeout=3.0).initialize()
        return True
    except (urllib.error.URLError, OSError, McpError, json.JSONDecodeError):
        return False


def start(extra: list[str]) -> int:
    if is_up():
        print("already running")
        return 0
    log = ROOT / "Saved" / "Logs" / "McpEditor.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    exe = ENGINE / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
    command = [str(exe), str(PROJECT), "-ModelContextProtocolStartServer", "-unattended", "-nosplash", "-nopause"]
    command += extra or ["-nullrhi"]
    command.append(f"-abslog={log}")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
    subprocess.Popen(
        command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    for _ in range(600):
        if is_up():
            # The server answers a moment before the editor's Python toolset is registered.
            for _ in range(60):
                try:
                    Client().python("'ok'")
                    break
                except McpError as exc:
                    if "not found" not in str(exc):
                        break
                time.sleep(1)
            print("editor up:", URL)
            return 0
        time.sleep(1)
    print("editor did not serve MCP; see", log)
    return 1


def main(argv: list[str]) -> int:
    command = argv[0] if argv else "help"
    if command == "start":
        return start(argv[1:])
    client = Client()
    if command == "stop":
        try:
            client.python("import unreal\nunreal.SystemLibrary.quit_editor()")
        except (McpError, OSError):
            pass
        return 0
    if command == "toolsets":
        print(client.tool("list_toolsets", {}))
    elif command == "tools":
        print(client.tool("describe_toolsets", {"toolset_names": argv[1:]}))
    elif command == "describe":
        print(client.tool("describe_tools", {"toolset_name": argv[1], "tool_names": argv[2:]}))
    elif command == "raw":
        print(client.tool(argv[1], json.loads(argv[2]) if len(argv) > 2 else {}))
    elif command == "call":
        arguments = json.loads(argv[3]) if len(argv) > 3 else {}
        value = client.call(argv[1], argv[2], **arguments)
        print(value if isinstance(value, str) else json.dumps(value, indent=1))
    elif command == "py":
        code = sys.stdin.read() if argv[1] == "-" else Path(argv[1]).read_text(encoding="utf-8")
        value = client.python(code)
        print(value if isinstance(value, str) else json.dumps(value, indent=1))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
