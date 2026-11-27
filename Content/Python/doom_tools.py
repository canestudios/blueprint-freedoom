"""An MCP tool that runs editor Python, for this project's scripts (tools/ue_mcp.py `Client.python`).

UE 5.8's toolsets run Python only in a sandbox without the `unreal` module. This tool runs a script as the editor's
own Python does, with what the scripts here rely on: top-level `await` (the script runs as a coroutine on an event
loop the engine's ticker steps once a frame, so `await asyncio.sleep(...)` lets the game run meanwhile), `unreal`
and `asyncio` in scope, and the value of the final expression as the result: a string as it is, anything else as
JSON, nothing for None.
"""

from __future__ import annotations

import ast
import asyncio
import json
import traceback
from typing import Any

import unreal
from toolset_registry import tool_call

_loop: asyncio.AbstractEventLoop | None = None
_ticker: Any = None
_running: set[asyncio.Task] = set()  # scripts whose result is not given yet


def _compile(code: str):
    """The script with its final expression's value kept in `__result__`."""
    tree = ast.parse(code, "<execute_python>", "exec")
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = tree.body[-1]
        tree.body[-1] = ast.copy_location(
            ast.Assign(targets=[ast.Name("__result__", ast.Store())], value=last.value), last)
    ast.fix_missing_locations(tree)
    return compile(tree, "<execute_python>", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str)


def _give(result: unreal.ToolCallAsyncResultString, scope: dict) -> None:
    """The script's value as the result; an error if it cannot be written, so that the caller is never left waiting."""
    try:
        text = _text(scope.get("__result__"))
    except Exception:  # noqa: BLE001
        result.set_error(traceback.format_exc())
        return
    result.set_value(text)


def _complete(task: asyncio.Task, result: unreal.ToolCallAsyncResultString, scope: dict) -> None:
    _running.discard(task)
    if task.cancelled():
        result.set_error("cancelled")
    elif task.exception() is not None:
        error = task.exception()
        result.set_error("".join(traceback.format_exception(type(error), error, error.__traceback__)))
    else:
        _give(result, scope)


def _tick(_delta: float) -> bool:
    """Runs what the loop has ready, once a frame, until every script has given its result."""
    global _ticker
    _loop.call_soon(_loop.stop)
    _loop.run_forever()
    if not _running:
        unreal.unregister_ticker_callback(_ticker)
        _ticker = None
    return True


@unreal.uclass()
class PythonTools(unreal.ToolsetDefinition):
    """Runs Python in the editor, with the `unreal` module."""

    @tool_call
    @staticmethod
    def execute_python(code: str) -> unreal.ToolCallAsyncResultString:
        """Runs a Python script in the editor on the game thread.

        Args:
            code: Python source. May contain top-level `await`.

        Returns:
            The value of the script's final expression: a string as it is, anything else as JSON, empty for None.
        """
        global _loop, _ticker
        result = unreal.ToolCallAsyncResultString()
        scope = {"__name__": "__execute_python__", "unreal": unreal, "asyncio": asyncio}
        try:
            compiled = _compile(code)
        except SyntaxError:
            result.set_error(traceback.format_exc())
            return result
        if _loop is None:
            _loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(_loop)
            coroutine = eval(compiled, scope)  # a coroutine when the script awaits, else it has run already
        except Exception:  # noqa: BLE001 - the script's own error is the tool's answer
            result.set_error(traceback.format_exc())
            return result
        if coroutine is None:
            _give(result, scope)
            return result
        task = _loop.create_task(coroutine)
        task.add_done_callback(lambda done: _complete(done, result, scope))
        _running.add(task)
        if _ticker is None:
            _ticker = unreal.register_ticker_callback(_tick)
        return result
