import ast
import json
import operator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

ToolHandler = Callable[..., Awaitable[str] | str]

_SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _safe_eval_ast(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _safe_eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPERATORS:
        return _SAFE_OPERATORS[type(node.op)](_safe_eval_ast(node.left), _safe_eval_ast(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPERATORS:
        return _SAFE_OPERATORS[type(node.op)](_safe_eval_ast(node.operand))
    raise ValueError(f"Operación no soportada en expresión: {ast.dump(node)}")


def ping_tool(message: str) -> str:
    """Herramienta de prueba de Fase 1: devuelve eco + timestamp UTC."""
    return json.dumps(
        {
            "ok": True,
            "echo": message,
            "server_time_utc": datetime.now(timezone.utc).isoformat(),
        },
        ensure_ascii=False,
    )


def calculate(expression: str) -> str:
    """Evalúa de forma segura una expresión aritmética."""
    try:
        parsed = ast.parse(expression.strip(), mode="eval")
        result = _safe_eval_ast(parsed)
        return json.dumps({"ok": True, "expression": expression, "result": result}, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)


class ToolRegistry:
    """Registro de herramientas compatibles con el formato OpenAI function calling."""

    def __init__(self, schemas: list[dict[str, Any]] | None = None):
        self._schemas: dict[str, dict[str, Any]] = {}
        self._handlers: dict[str, ToolHandler] = {}
        if schemas:
            for item in schemas:
                name = item["function"]["name"]
                self._schemas[name] = item

    def register(self, name: str, handler: ToolHandler, schema: dict[str, Any] | None = None) -> None:
        if schema is not None:
            self._schemas[name] = schema
        self._handlers[name] = handler

    @property
    def schemas(self) -> list[dict[str, Any]]:
        return [self._schemas[name] for name in self._handlers if name in self._schemas]

    async def execute(self, name: str, arguments_json: str) -> str:
        if name not in self._handlers:
            return json.dumps({"ok": False, "error": f"Herramienta desconocida: {name}"}, ensure_ascii=False)

        try:
            kwargs = json.loads(arguments_json) if arguments_json else {}
            if not isinstance(kwargs, dict):
                raise ValueError("Los argumentos de la herramienta deben ser un objeto JSON.")
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"JSON inválido: {exc}"}, ensure_ascii=False)

        try:
            handler = self._handlers[name]
            result = handler(**kwargs)
            if hasattr(result, "__await__"):
                result = await result
            return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)


def _load_shared_schemas() -> list[dict[str, Any]]:
    schema_path = Path(__file__).resolve().parents[3] / "packages" / "shared" / "tools_schema.json"
    if schema_path.exists():
        data = json.loads(schema_path.read_text(encoding="utf-8"))
        return data.get("tools", [])
    return []


def create_default_registry() -> ToolRegistry:
    registry = ToolRegistry(schemas=_load_shared_schemas())
    registry.register(
        "ping_tool",
        ping_tool,
        schema=registry._schemas.get("ping_tool")
        or {
            "type": "function",
            "function": {
                "name": "ping_tool",
                "description": "Herramienta de prueba de Fase 1. Devuelve un eco del mensaje recibido junto con la marca de tiempo del servidor.",
                "parameters": {
                    "type": "object",
                    "properties": {"message": {"type": "string", "description": "Mensaje de prueba."}},
                    "required": ["message"],
                },
            },
        },
    )
    registry.register(
        "calculate",
        calculate,
        schema=registry._schemas.get("calculate")
        or {
            "type": "function",
            "function": {
                "name": "calculate",
                "description": "Evalúa una expresión matemática básica de forma segura.",
                "parameters": {
                    "type": "object",
                    "properties": {"expression": {"type": "string", "description": "Expresión aritmética."}},
                    "required": ["expression"],
                },
            },
        },
    )
    return registry
