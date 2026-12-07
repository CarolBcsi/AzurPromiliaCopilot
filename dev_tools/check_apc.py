"""
APC static code-quality guardrails (runs in CI and `tests/base/test_static_guards.py`).

Catches bug classes that Ruff's generic rules cannot see on their own:
1. Passing a `ClickButton` (or any object lacking `.match()`) to `appear()` / `appear_then_click()` /
   `match_template()` / `image_color_count()` — prevents runtime `AttributeError: 'ClickButton' object
   has no attribute 'match'`.
2. Any `time.sleep()` or `from time import sleep` inside `tasks/` (outside explicitly allowlisted
   non-UI files: background frame reader thread & external desktop browser login tool).
3. Inverted or out-of-bounds 1280x720 coordinate boxes in `ClickButton((x1, y1, x2, y2))` /
   `Ocr((x1, y1, x2, y2))` / `DigitCounter((x1, y1, x2, y2))`.
"""
import ast
import importlib
import pathlib
import sys
from typing import List

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from module.base.button import ClickButton  # noqa: E402

SLEEP_ALLOWLIST = frozenset({
    # Background screenshot producer thread pacing (produces frames, not a UI wait)
    'tasks/combat/controller.py',
    # Interactive desktop browser login tool polling external Chrome window cookies while user signs in
    'tasks/tool/cloud_login.py',
})

TEMPLATE_MATCH_METHODS = frozenset({
    'appear',
    'appear_then_click',
    'match_template',
    'image_color_count',
})

BOX_CTORS = frozenset({
    'ClickButton',
    'Ocr',
    'Digit',
    'DigitCounter',
})

FORBIDDEN_ATTR_TYPOS = {
    'nav_mounted': 'MapControl uses `nav_riding` / `is_mounted()` / `ensure_on_foot()`, never `nav_mounted`',
}


def _num_val(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _num_val(node.operand)
        if inner is not None:
            return -inner
    return None


def check_click_button_in_appear(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    """Fail if any `.appear*()` / `.match_template()` call passes a `ClickButton`."""
    errors: List[str] = []
    for base in ('tasks', 'module'):
        base_dir = root / base
        if not base_dir.is_dir():
            continue
        for py in sorted(base_dir.rglob('*.py')):
            rel = py.relative_to(root).as_posix()
            try:
                tree = ast.parse(py.read_text(encoding='utf-8'), filename=str(py))
            except SyntaxError as e:
                errors.append(f'{rel}: SyntaxError: {e}')
                continue

            # Local ClickButton assignments inside this file (catches even non-uppercase locals)
            local_click_buttons = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                    fn = node.value.func
                    fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else '')
                    if fname == 'ClickButton':
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Name):
                                local_click_buttons.add(tgt.id)

            mod = None
            mod_name = '.'.join(py.relative_to(root).with_suffix('').parts)
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                if node.func.attr not in TEMPLATE_MATCH_METHODS or not node.args:
                    continue
                arg0 = node.args[0]
                if isinstance(arg0, ast.Name):
                    if arg0.id in local_click_buttons:
                        errors.append(
                            f'{rel}:{node.lineno}: `{node.func.attr}({arg0.id})` passes a ClickButton '
                            f'(no .match() method); use `click_interval({arg0.id}, ...)` or a template ButtonWrapper.'
                        )
                        continue
                    if arg0.id.isupper():
                        if mod is None:
                            try:
                                mod = importlib.import_module(mod_name)
                            except Exception:
                                continue
                        obj = getattr(mod, arg0.id, None)
                        if isinstance(obj, ClickButton):
                            errors.append(
                                f'{rel}:{node.lineno}: `{node.func.attr}({arg0.id})` passes imported ClickButton '
                                f'(no .match() method); use `click_interval({arg0.id}, ...)` or a template asset.'
                            )
                elif isinstance(arg0, ast.Attribute) and arg0.attr.isupper() and isinstance(arg0.value, ast.Name):
                    if mod is None:
                        try:
                            mod = importlib.import_module(mod_name)
                        except Exception:
                            continue
                    owner = getattr(mod, arg0.value.id, None)
                    obj = getattr(owner, arg0.attr, None) if owner is not None else None
                    if isinstance(obj, ClickButton):
                        errors.append(
                            f'{rel}:{node.lineno}: `{node.func.attr}({arg0.value.id}.{arg0.attr})` '
                            f'passes a ClickButton.'
                        )
    return errors


def check_no_sleep_in_tasks(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    """Fail if any non-allowlisted file in `tasks/` calls `time.sleep()` or `sleep()`."""
    errors: List[str] = []
    tasks_dir = root / 'tasks'
    if not tasks_dir.is_dir():
        return errors
    for py in sorted(tasks_dir.rglob('*.py')):
        rel = py.relative_to(root).as_posix()
        if rel in SLEEP_ALLOWLIST:
            continue
        tree = ast.parse(py.read_text(encoding='utf-8'), filename=str(py))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == 'sleep':
                if isinstance(node.value, ast.Name) and node.value.id == 'time':
                    errors.append(
                        f'{rel}:{node.lineno}: forbidden `time.sleep` in tasks/; '
                        f'use screenshot-driven `for _ in self.loop():` + `Timer` or `TouchBuilder.wait()`.'
                    )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'sleep':
                errors.append(
                    f'{rel}:{node.lineno}: forbidden `sleep()` in tasks/; '
                    f'use screenshot-driven `for _ in self.loop():` + `Timer`.'
                )
    return errors


def check_box_coordinates(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    """Fail if any literal 4-tuple box passed to ClickButton / Ocr / DigitCounter is inverted or out of 1280x720."""
    errors: List[str] = []
    for base in ('tasks', 'module'):
        base_dir = root / base
        if not base_dir.is_dir():
            continue
        for py in sorted(base_dir.rglob('*.py')):
            rel = py.relative_to(root).as_posix()
            tree = ast.parse(py.read_text(encoding='utf-8'), filename=str(py))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                fn = node.func
                fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else '')
                if fname not in BOX_CTORS:
                    continue
                arg0 = node.args[0]
                if isinstance(arg0, ast.Tuple) and len(arg0.elts) == 4:
                    vals = [_num_val(e) for e in arg0.elts]
                    if all(v is not None for v in vals):
                        x1, y1, x2, y2 = vals
                        if x1 < 0 or y1 < 0 or x2 > 1280 or y2 > 720 or x1 >= x2 or y1 >= y2:
                            errors.append(
                                f'{rel}:{node.lineno}: invalid {fname} area ({x1}, {y1}, {x2}, {y2}) for 1280x720.'
                            )
    return errors


def check_forbidden_attr_typos(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    """Fail if any file in `tasks/` or `module/` references known non-existent state attribute typos."""
    errors: List[str] = []
    for base in ('tasks', 'module'):
        base_dir = root / base
        if not base_dir.is_dir():
            continue
        for py in sorted(base_dir.rglob('*.py')):
            rel = py.relative_to(root).as_posix()
            tree = ast.parse(py.read_text(encoding='utf-8'), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTR_TYPOS:
                    errors.append(f'{rel}:{node.lineno}: `{node.attr}` is invalid ({FORBIDDEN_ATTR_TYPOS[node.attr]}).')
                elif (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in ('getattr', 'hasattr', 'setattr')
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in FORBIDDEN_ATTR_TYPOS
                ):
                    bad = node.args[1].value
                    errors.append(
                        f'{rel}:{node.lineno}: `{node.func.id}(..., {bad!r})` is invalid ({FORBIDDEN_ATTR_TYPOS[bad]}).'
                    )
    return errors


def run_all_checks(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    return (
        check_click_button_in_appear(root)
        + check_no_sleep_in_tasks(root)
        + check_box_coordinates(root)
        + check_forbidden_attr_typos(root)
    )


def main() -> int:
    errors = run_all_checks(PROJECT_ROOT)
    if errors:
        print(f'APC static guards FAILED ({len(errors)} issue(s)):', file=sys.stderr)
        for err in errors:
            print(f'  - {err}', file=sys.stderr)
        return 1
    print('APC static guards passed: 0 ClickButton->appear bugs, 0 forbidden sleeps in tasks/, 0 invalid boxes.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
