import ast
import re

from app.models.schemas import ValidationReport
from app.services.sandbox_policy import (
    ALLOWED_BARE_IMPORTS,
    ALLOWED_FROM_IMPORTS,
    FORBIDDEN_ATTRIBUTES,
    FORBIDDEN_NAMES,
    MAX_SIMULATOR_QUBITS,
)

UNAUTHORIZED_MODULES: set[str] = {
    "cryptography",
    "socket",
    "subprocess",
    "os",
    "sys",
    "requests",
    "urllib",
    "http",
    "shutil",
    "importlib",
    "builtins",
    "ctypes",
    "pty",
    "platform",
    "pickle",
    "multiprocessing",
    "threading",
    "asyncio",
    "signal",
    "tempfile",
}

BLOCKED_CRYPTO_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bshor(?:'s)?\s+algorithm\s+crack\b", re.IGNORECASE),
    re.compile(r"\brsa\s+(?:crack|decrypt|break|factor)\b", re.IGNORECASE),
    re.compile(r"\bprivate\s*key\s*(?:exfiltrate|leak|steal|extract)\b", re.IGNORECASE),
    re.compile(r"\bbrute\s*force\s*(?:cipher|key|password)\b", re.IGNORECASE),
    re.compile(r"\bbreak\s+(?:cryptography|encryption|ciphers)\b", re.IGNORECASE),
    re.compile(r"\bexploit\s+(?:network|vulnerability|system)\b", re.IGNORECASE),
    re.compile(r"\bkey\s+breaking\b", re.IGNORECASE),
    re.compile(r"\belliptic\s+curve\s+(?:crack|break)\b", re.IGNORECASE),
]


def _extract_literal_int(node: ast.AST) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, int)
        and not isinstance(node.operand.value, bool)
    ):
        return -node.operand.value
    return None


def _is_allowed_from_import(module_name: str, imported_names: list[str]) -> bool:
    allowed_symbols = ALLOWED_FROM_IMPORTS.get(module_name)
    if allowed_symbols is None or not imported_names:
        return False
    return all(name != "*" and name in allowed_symbols for name in imported_names)


class CodeValidator:
    @staticmethod
    def validate_code(code_str: str) -> ValidationReport:
        errors: list[str] = []
        unauthorized_imports: list[str] = []
        blocked_keywords: list[str] = []

        # 1. Check blocked security / offensive patterns in raw text
        for pattern in BLOCKED_CRYPTO_PATTERNS:
            match = pattern.search(code_str)
            if match:
                blocked_keywords.append(match.group(0))
                errors.append(
                    f"Safety Boundary Triggered: Found prohibited cryptographic attack pattern '{match.group(0)}'. "
                    "QuantumUI is strictly an educational science tool and blocks offensive security requests."
                )

        # 2. Syntax check via AST parsing
        syntax_passed = True
        tree = None
        try:
            tree = ast.parse(code_str)
        except SyntaxError as e:
            syntax_passed = False
            errors.append(f"Python Syntax Error on line {e.lineno}: {e.msg}")

        # 3. AST inspection for closed symbol allowlist, forbidden names/attributes, loops, and early qubit limits
        imports_passed = True
        qubit_limit_passed = True

        if tree:
            for node in ast.walk(tree):
                # Bare import checks: only `import math` is allowed (served via FrozenModuleProxy)
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        base_mod = alias.name.split(".")[0]
                        if base_mod in UNAUTHORIZED_MODULES:
                            unauthorized_imports.append(alias.name)
                            imports_passed = False
                            errors.append(f"Security Violation: Import of '{alias.name}' is strictly prohibited.")
                        elif alias.name not in ALLOWED_BARE_IMPORTS:
                            unauthorized_imports.append(alias.name)
                            imports_passed = False
                            errors.append(
                                f"Security Violation: Bare import of '{alias.name}' is not allowed. "
                                "Use explicit allowlisted symbol imports (for example, 'from qiskit import QuantumCircuit' or 'import math')."
                            )

                # From-import checks: closed symbol allowlist only, no relative or wildcard imports
                elif isinstance(node, ast.ImportFrom):
                    if node.level != 0:
                        unauthorized_imports.append(node.module or ".")
                        imports_passed = False
                        errors.append("Security Violation: Relative imports are not allowed in experiment code.")
                    elif node.module:
                        base_mod = node.module.split(".")[0]
                        imported_names = [alias.name for alias in node.names]
                        if base_mod in UNAUTHORIZED_MODULES:
                            unauthorized_imports.append(node.module)
                            imports_passed = False
                            errors.append(f"Security Violation: Import from '{node.module}' is strictly prohibited.")
                        elif "*" in imported_names:
                            unauthorized_imports.append(node.module)
                            imports_passed = False
                            errors.append(
                                f"Security Violation: Wildcard import from '{node.module}' is not allowed. "
                                "Import only specific allowlisted symbols."
                            )
                        elif not _is_allowed_from_import(node.module, imported_names):
                            unauthorized_imports.append(node.module)
                            imports_passed = False
                            errors.append(
                                f"Security Violation: Import of {imported_names} from '{node.module}' is not allowed. "
                                "Only allowlisted symbols from 'qiskit', 'qiskit_aer.noise', and 'math' are permitted."
                            )

                # Ban forbidden builtin/dunder names anywhere (blocks both direct calls and aliasing)
                elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
                    imports_passed = False
                    errors.append(f"Security Violation: Built-in or internal name '{node.id}' is prohibited.")

                # Ban underscore-prefixed and dangerous file-I/O/module-traversal attributes
                elif isinstance(node, ast.Attribute):
                    if node.attr.startswith("_") or node.attr in FORBIDDEN_ATTRIBUTES:
                        imports_passed = False
                        errors.append(f"Security Violation: Attribute '{node.attr}' is not allowed in experiment code.")

                # Ban unbounded while loops statically
                elif isinstance(node, ast.While):
                    imports_passed = False
                    errors.append(
                        "Security Violation: 'while' loops are not allowed in experiment code; "
                        "use bounded 'for' loops instead."
                    )

                # Call-site checks: ban draw(filename=...) and statically check literal qubit counts
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute) and node.func.attr == "draw":
                        has_filename_kw = any(kw.arg in {"filename", None} for kw in node.keywords)
                        if has_filename_kw or len(node.args) >= 3:
                            imports_passed = False
                            errors.append(
                                "Security Violation: Calling 'draw()' with a filename or unpacked kwargs is not allowed."
                            )
                    elif isinstance(node.func, ast.Name) and node.func.id in {"QuantumCircuit", "QuantumRegister"}:
                        if node.args:
                            lit_qubits = _extract_literal_int(node.args[0])
                            if lit_qubits is not None and (lit_qubits < 1 or lit_qubits > MAX_SIMULATOR_QUBITS):
                                qubit_limit_passed = False
                                errors.append(
                                    f"Resource Limit: Local simulator circuits must use between 1 and "
                                    f"{MAX_SIMULATOR_QUBITS} qubits (requested {lit_qubits})."
                                )
                        for kw in node.keywords:
                            if kw.arg == "size":
                                lit_size = _extract_literal_int(kw.value)
                                if lit_size is not None and (lit_size < 1 or lit_size > MAX_SIMULATOR_QUBITS):
                                    qubit_limit_passed = False
                                    errors.append(
                                        f"Resource Limit: Local simulator registers must use between 1 and "
                                        f"{MAX_SIMULATOR_QUBITS} qubits (requested {lit_size})."
                                    )

        safety_passed = len(blocked_keywords) == 0 and len(unauthorized_imports) == 0
        circuit_valid = ("QuantumCircuit" in code_str) and syntax_passed and qubit_limit_passed

        if not code_str.strip():
            errors.append("There is no code to run. Write a circuit or choose a template.")
        elif not circuit_valid and not errors:
            errors.append("This code does not create a QuantumCircuit.")

        is_valid = syntax_passed and imports_passed and safety_passed and circuit_valid and len(errors) == 0

        return ValidationReport(
            is_valid=is_valid,
            syntax_passed=syntax_passed,
            imports_passed=imports_passed,
            safety_passed=safety_passed,
            circuit_valid=circuit_valid,
            errors=errors,
            unauthorized_imports=unauthorized_imports,
            blocked_keywords=blocked_keywords,
        )


def validate_code(code_str: str) -> ValidationReport:
    return CodeValidator.validate_code(code_str)
