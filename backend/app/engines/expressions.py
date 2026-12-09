import ast
import math
import operator

from app.engines.tabular import DataError, value_type

arithmetic = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}
comparison = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
}
functions = {
    "abs": (abs, 1, 1), "round": (round, 1, 2), "min": (min, 1, 10),
    "max": (max, 1, 10), "sqrt": (math.sqrt, 1, 1), "ceil": (math.ceil, 1, 1),
    "floor": (math.floor, 1, 1),
}
allowed = (
    ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.UnaryOp,
    ast.BoolOp, ast.Compare, ast.Call, ast.And, ast.Or, ast.Not, ast.UAdd, ast.USub,
    *arithmetic, *comparison,
)


def numeric(value):
    if isinstance(value, bool) or value is None:
        raise DataError("Expected a numeric value")
    if isinstance(value, str):
        value = value.strip()
        if len(value) > 80:
            raise DataError("Numeric value exceeds the supported range")
        try:
            value = int(value)
        except ValueError:
            try:
                value = float(value)
            except ValueError as exc:
                raise DataError("Expected a numeric value") from exc
    if not isinstance(value, (int, float)) or abs(value) > 1e100 or not math.isfinite(value):
        raise DataError("Numeric value exceeds the supported range")
    return value


def compatible(left, right):
    if value_type(left) in {"integer", "number"} and value_type(right) in {"integer", "number"}:
        return numeric(left), numeric(right)
    return left, right


class Expression:
    def __init__(self, text, columns=None):
        if not isinstance(text, str) or not text.strip() or len(text) > 1024:
            raise DataError("Expression must contain between 1 and 1024 characters")
        self.columns = None if columns is None else set(columns)
        try:
            tree = ast.parse(text.strip(), mode="eval")
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise DataError("Invalid expression syntax") from exc
        nodes = list(ast.walk(tree))
        if len(nodes) > 100 or any(not isinstance(node, allowed) for node in nodes):
            raise DataError("Expression contains an unsupported element")
        function_names = {id(node.func) for node in nodes if isinstance(node, ast.Call)}
        for node in nodes:
            if isinstance(node, ast.Call):
                self.validate_call(node)
            elif isinstance(node, ast.Name) and id(node) not in function_names:
                self.validate_column(node.id)
            elif isinstance(node, ast.Constant):
                if type(node.value) not in {str, int, float, bool, type(None)}:
                    raise DataError("Unsupported expression literal")
                if type(node.value) in {int, float}:
                    numeric(node.value)
        self.tree = tree.body

    def validate_column(self, name):
        if self.columns is not None and name not in self.columns:
            raise DataError(f"Unknown expression column: {name!r}")

    def validate_call(self, node):
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise DataError("Only approved expression functions are supported")
        name = node.func.id
        if name == "col":
            if (len(node.args) != 1 or not isinstance(node.args[0], ast.Constant)
                    or not isinstance(node.args[0].value, str)):
                raise DataError("Use col(\"column name\") to reference a column")
            self.validate_column(node.args[0].value)
        elif name not in functions or not functions[name][1] <= len(node.args) <= functions[name][2]:
            raise DataError(f"Invalid function or arguments: {name}")

    def __call__(self, row):
        try:
            return self.evaluate(self.tree, row)
        except (ArithmeticError, TypeError, ValueError) as exc:
            if isinstance(exc, DataError):
                raise
            raise DataError("Expression could not be evaluated with these row values") from exc

    def evaluate(self, node, row):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return row.get(node.id)
        if isinstance(node, ast.BinOp):
            left = numeric(self.evaluate(node.left, row))
            right = numeric(self.evaluate(node.right, row))
            return numeric(arithmetic[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp):
            value = self.evaluate(node.operand, row)
            if isinstance(node.op, ast.Not):
                return not value
            return -numeric(value) if isinstance(node.op, ast.USub) else numeric(value)
        if isinstance(node, ast.BoolOp):
            values = (self.evaluate(item, row) for item in node.values)
            return all(values) if isinstance(node.op, ast.And) else any(values)
        if isinstance(node, ast.Compare):
            left = self.evaluate(node.left, row)
            for comparator, operation in zip(node.comparators, node.ops):
                right = self.evaluate(comparator, row)
                if not comparison[type(operation)](*compatible(left, right)):
                    return False
                left = right
            return True
        if isinstance(node, ast.Call):
            name = node.func.id
            if name == "col":
                return row.get(node.args[0].value)
            args = [numeric(self.evaluate(argument, row)) for argument in node.args]
            if name == "round" and len(args) == 2 and (type(args[1]) is not int or abs(args[1]) > 30):
                raise DataError("Rounding precision must be an integer between -30 and 30")
            result = args[0] if name in {"min", "max"} and len(args) == 1 else functions[name][0](*args)
            return numeric(result)
        raise DataError("Unsupported expression")
