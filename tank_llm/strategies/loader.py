"""Validate the supported Python subset before compiling a strategy."""

import ast
import inspect
import json

ALLOWED = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Assign,
    ast.If,
    ast.Expr,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.Dict,
    ast.Subscript,
    ast.Attribute,
    ast.Call,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
)
BUILTINS = {"abs": abs, "min": min, "max": max}


class StrategyValidationError(ValueError):
    """A controlled validation message safe to log and return to the model."""


def load_strategy(raw):
    if not isinstance(raw, str):
        raise StrategyValidationError("Response must be a JSON string")
    try:
        response = json.loads(raw)
    except json.JSONDecodeError:
        raise StrategyValidationError("Response must be valid JSON") from None
    if (
        not isinstance(response, dict)
        or set(response) != {"version", "source"}
        or type(response["version"]) is not int
        or response["version"] != 1
    ):
        raise StrategyValidationError("Expected version 1 and source")
    source = response["source"]
    if not isinstance(source, str):
        raise StrategyValidationError("Source must be a string")
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        raise StrategyValidationError(
            f"Invalid Python syntax at line {error.lineno}"
        ) from None
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise StrategyValidationError("Expected one method")
    method = tree.body[0]
    if method.name != "decide" or method.decorator_list or method.returns:
        raise StrategyValidationError("Expected undecorated decide")
    args = method.args
    if (
        [a.arg for a in args.args] != ["self", "observation"]
        or args.posonlyargs
        or args.kwonlyargs
        or args.vararg
        or args.kwarg
        or args.defaults
        or any(a.annotation for a in args.args)
    ):
        raise StrategyValidationError("Expected decide(self, observation)")
    nodes = list(ast.walk(tree))
    if len(nodes) > 600:
        raise StrategyValidationError(
            f"Strategy has {len(nodes)} AST nodes; limit is 600"
        )
    for node in nodes:
        if not isinstance(node, ALLOWED):
            line = f" at line {node.lineno}" if hasattr(node, "lineno") else ""
            raise StrategyValidationError(
                f"Unsupported Python syntax: {type(node).__name__}{line}"
            )
        if isinstance(node, ast.FunctionDef) and node is not method:
            raise StrategyValidationError("Nested methods prohibited")
        if isinstance(node, ast.Name) and (
            node.id.startswith("_")
            or (
                isinstance(node.ctx, ast.Store)
                and node.id in {"self", "observation", *BUILTINS}
            )
        ):
            raise StrategyValidationError("Invalid variable")
        if isinstance(node, ast.Attribute):
            state = (
                isinstance(node.value, ast.Name)
                and node.value.id == "self"
                and node.attr == "strategy_state"
            )
            if not state and not (
                node.attr == "get" and isinstance(node.ctx, ast.Load)
            ):
                raise StrategyValidationError("Unsupported attribute")
        if isinstance(node, ast.Call):
            if node.keywords or not (
                isinstance(node.func, ast.Name)
                and node.func.id in BUILTINS
                or isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
            ):
                raise StrategyValidationError("Unsupported call")
        if isinstance(node, ast.Constant) and not isinstance(
            node.value, (str, int, float, bool, type(None))
        ):
            raise StrategyValidationError("Unsupported constant")
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if not isinstance(target, (ast.Name, ast.Subscript)):
                    raise StrategyValidationError(
                        f"Only locals and dict entries may be assigned at line {node.lineno}; "
                        "use separate assignments instead of unpacking"
                    )
    namespace = {}
    exec(
        compile(tree, "<generated-strategy>", "exec"),
        {"__builtins__": BUILTINS},
        namespace,
    )
    function = namespace["decide"]
    if list(inspect.signature(function).parameters) != ["self", "observation"]:
        raise StrategyValidationError("Invalid signature")
    return function
