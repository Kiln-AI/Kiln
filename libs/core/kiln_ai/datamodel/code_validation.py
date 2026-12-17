"""Shared validation for user-authored Python source (code tools and code judges)."""

import ast
from typing import NoReturn

# Max UTF-8 size of a code tool's or code judge's source. Validation parses and
# compiles the source on each uncached load, and the sandbox child compiles it
# on each call, at roughly 0.3-0.6s per MB, so keep this bounded.
MAX_CODE_SOURCE_BYTES = 2 * 1024 * 1024


def _raise_too_large(size: str) -> NoReturn:
    raise ValueError(
        f"Code is too large ({size}). Maximum size is "
        f"{MAX_CODE_SOURCE_BYTES // (1024 * 1024)}MB."
    )


def parse_user_code(code: str, filename: str) -> ast.Module:
    """Check the size of `code`, compile it, and return its parsed module tree.

    `filename` names the source in syntax error messages. Raises ValueError when
    the source is too large, has a syntax error, or is too deeply nested or
    complex for the parser or compiler. Callers check the entry point on the
    returned tree.
    """
    # Every character is at least one UTF-8 byte, so a source with more characters
    # than the cap is rejected without encoding it.
    if len(code) > MAX_CODE_SOURCE_BYTES:
        _raise_too_large(f"over {MAX_CODE_SOURCE_BYTES} bytes")
    try:
        size = len(code.encode("utf-8"))
    except UnicodeEncodeError as e:
        # A lone surrogate, such as a JSON body with "\ud800", has no UTF-8 form.
        raise ValueError(
            "Code contains characters that can't be encoded as UTF-8."
        ) from e
    if size > MAX_CODE_SOURCE_BYTES:
        _raise_too_large(f"{size} bytes")

    # Compile the string, not the AST: on Python 3.11, compiling a tree hits
    # the recursion limit on far shallower code (e.g. long elif chains).
    try:
        compile(code, filename, "exec")
        return ast.parse(code, filename)
    except SyntaxError as e:
        raise ValueError(f"Code has a syntax error: {e}") from e
    except (RecursionError, MemoryError) as e:
        # Deeply nested or very long expressions exhaust the parser or the
        # compiler. Report them as invalid code, not as an internal error.
        raise ValueError(
            "Code is too deeply nested or too complex to compile. "
            "Split long expressions or deeply nested blocks."
        ) from e


def defines_module_level_function(tree: ast.Module, name: str) -> bool:
    """Whether `tree` defines a sync or async function `name` at module level."""
    return any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
        for node in ast.iter_child_nodes(tree)
    )
