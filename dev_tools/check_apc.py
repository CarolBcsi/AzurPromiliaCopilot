"""
APC static code-quality guardrails (runs in CI and `tests/base/test_static_guards.py`).

Catches bug classes that Ruff's generic rules cannot see on their own:
1. Passing a `ClickButton` (or any object lacking `.match()`) to `appear()` / `appear_then_click()` /
   `match_template()` / `image_color_count()` — prevents runtime `AttributeError: 'ClickButton' object
   has no attribute 'match'`.
2. Any `time.sleep()` or `from time import sleep` inside `tasks/` (outside explicitly allowlisted
   non-UI files: background frame reader thread & external desktop browser login tool).
10. Inverted or out-of-bounds 1280x720 coordinate boxes in `ClickButton((x1, y1, x2, y2))` /
    `Ocr((x1, y1, x2, y2))` / `DigitCounter((x1, y1, x2, y2))`.
4. OCR abuse (ALAS / StarRailCopilot template-first discipline):
   - Zero `Ocr` / `Digit` / `DigitCounter` / `Duration` construction in `tasks/base/page.py` and `tasks/base/ui.py`.
   - Frozen `POPUP_OCR_ALLOWLIST` on `tasks/base/popup.py` (`ui_additional` hot path): fixed popups/headers/buttons
     must be `.webp` `Asset` templates extracted via `python -m dev_tools.asset`.
   - Strict `1280x720` OCR area budget (`<= 420,000 px`, <= 45% of screen) and ban on dynamic full-frame
     `Ocr((0, 0, w, h))` gameplay OCR outside the frozen `LARGE_OCR_ALLOWLIST`.
   - Every `Ocr` / `Digit` / `DigitCounter` / `Duration` in `tasks/` must declare an explicit `name='...'` for
     runtime `[<NAME> 0.058s]` profiling, and fixed literal boxes must be module-level constants rather than
     recreated inside functions or `self.loop()` bodies.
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

OCR_CTORS = frozenset({
    'Ocr',
    'Digit',
    'DigitCounter',
    'Duration',
    'PriceOcr',
    'PriceBarOcr',
    'LimitOcr',
})

# Maximum single Ocr region area (45% of 1280x720 = 414,720 px -> 420,000 px cap).
# Full-screen gameplay/minigame/combat OCR is strictly banned; only dynamic 2D map label canvases,
# external channel/cloud app lobbies, and dynamic multi-column event/trial/shop content panes are allowlisted.
MAX_OCR_AREA_PX = 420_000
LARGE_OCR_ALLOWLIST = frozenset({
    ('tasks/freebies/event.py', 'OCR_EVENT_CLAIM'),
    ('tasks/freebies/trial.py', 'OCR_HERO_TRIAL_CONTENT'),
    ('tasks/home/scene.py', 'OCR_RARE_GRID'),
    ('tasks/login/login.py', 'OCR_CHANNEL_SDK'),
    ('tasks/login/login.py', 'OCR_BILI_CLOUD_LOBBY'),
    ('tasks/map/bigmap/bigmap.py', 'OCR_LABELS'),
    ('tasks/map/bigmap/bigmap.py', 'OCR_WORLDMAP'),
    # Pre-cropped upscaled kibo name badge patch (`up` is a small sub-crop, not a 1280x720 frame)
    ('tasks/kibo/catch.py', 'OCR_CATCH_UP_PATCH'),
})

ZERO_OCR_BASE_FILES = frozenset({
    'tasks/base/page.py',
    'tasks/base/ui.py',
})

# Frozen allowlist for tasks/base/popup.py (runs on ui_additional hot path).
# Never add fixed-UI headers/buttons here; extract a .webp Asset via `python -m dev_tools.asset` instead.
POPUP_OCR_ALLOWLIST = frozenset({
    'OCR_STORY_SUMMARY',
    'OCR_CLICK_BLANK',
    'OCR_EGG_OBTAINED_TITLE',
    'OCR_EGG_OBTAINED_NAME',
    'OCR_MINIGAME_REWARD',
    'OCR_MINIGAME_START',
    'OCR_EXPLORE_SECRET',
    'OCR_PUZZLE_GRID',
    'OCR_PUZZLE_GRID_EDITOR',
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


def check_ocr_discipline(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    """
    Enforce ALAS / StarRailCopilot template-first OCR discipline across `tasks/`:
    1. Zero `Ocr` / `Digit` / `DigitCounter` / `Duration` construction in `tasks/base/page.py` and `tasks/base/ui.py`.
    2. Frozen `POPUP_OCR_ALLOWLIST` in `tasks/base/popup.py` (any new popup/header/button must be an `Asset` template).
    3. `Ocr` area budget `<= 420,000 px` (<= 45% of 1280x720) & ban dynamic full-frame `(0, 0, w, h)` outside
       `LARGE_OCR_ALLOWLIST`.
    4. Every `Ocr` / `Digit` / `DigitCounter` / `Duration` in `tasks/` must pass an explicit `name=...`.
    5. Fixed literal-tuple `Ocr((x1, y1, x2, y2))` boxes must be module-level constants, never constructed inside
       functions or `self.loop()` bodies.
    """
    errors: List[str] = []
    tasks_dir = root / 'tasks'
    if not tasks_dir.is_dir():
        return errors

    for py in sorted(tasks_dir.rglob('*.py')):
        rel = py.relative_to(root).as_posix()
        try:
            tree = ast.parse(py.read_text(encoding='utf-8'), filename=str(py))
        except SyntaxError as e:
            errors.append(f'{rel}: SyntaxError: {e}')
            continue

        # Map Call node id -> assigned variable name (if any) and whether inside a function/method
        assigned_name = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        assigned_name[id(node.value)] = tgt.id
                        break

        in_func_calls = set()
        for fn_node in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            for sub in ast.walk(fn_node):
                if isinstance(sub, ast.Call):
                    in_func_calls.add(id(sub))

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            fn = node.func
            fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else '')
            if fname not in OCR_CTORS:
                continue

            # Rule 1: Zero OCR construction in page.py and ui.py
            if rel in ZERO_OCR_BASE_FILES:
                errors.append(
                    f'{rel}:{node.lineno}: forbidden `{fname}(...)` in `{rel}`; '
                    f'page graph and UI routing must use `.webp` `Asset` templates (`dev_tools.asset`).'
                )
                continue

            # Extract explicit name=... keyword
            ocr_label = None
            has_name_kw = False
            for kw in node.keywords:
                if kw.arg == 'name':
                    has_name_kw = True
                    if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        ocr_label = kw.value.value
                    break
            var_name = assigned_name.get(id(node)) or ocr_label or ''

            # Rule 2: Frozen tasks/base/popup.py OCR allowlist
            if rel == 'tasks/base/popup.py' and var_name not in POPUP_OCR_ALLOWLIST:
                errors.append(
                    f'{rel}:{node.lineno}: new `{fname}` ({var_name or "unnamed"}) is forbidden in '
                    f'`tasks/base/popup.py` (`ui_additional` hot path); extract a `.webp` `Asset` template '
                    f'via `python -m dev_tools.asset`.'
                )

            # Rule 4: Explicit name=... required for runtime `[NAME 0.058s]` observability
            if not has_name_kw:
                errors.append(
                    f'{rel}:{node.lineno}: `{fname}(...)` must specify `name=...` so OCR latency logs are traceable.'
                )

            arg0 = node.args[0]
            if isinstance(arg0, ast.Tuple) and len(arg0.elts) == 4:
                vals = [_num_val(e) for e in arg0.elts]
                if all(v is not None for v in vals):
                    x1, y1, x2, y2 = vals
                    area = (x2 - x1) * (y2 - y1)
                    # Rule 3a: Literal area budget <= 420,000 px
                    if area > MAX_OCR_AREA_PX and (rel, var_name) not in LARGE_OCR_ALLOWLIST:
                        errors.append(
                            f'{rel}:{node.lineno}: `{var_name or fname}` box ({x1}, {y1}, {x2}, {y2}) covers '
                            f'{int(area)} px (> {MAX_OCR_AREA_PX} px budget); crop tightly to the dynamic text '
                            f'or replace fixed UI checks with a `.webp` `Asset` template.'
                        )
                    # Rule 5: Ban inline constant-box Ocr((x1, y1, x2, y2)) inside functions/loops
                    if id(node) in in_func_calls:
                        errors.append(
                            f'{rel}:{node.lineno}: fixed-box `{fname}(({x1}, {y1}, {x2}, {y2}), ...)` inside a '
                            f'function/loop; hoist to a module-level `OCR_*` constant (or use an `Asset` template).'
                        )
                else:
                    # Rule 3b: Ban dynamic full-frame Ocr((0, 0, w, h)) outside LARGE_OCR_ALLOWLIST
                    if (
                        fname == 'Ocr'
                        and vals[0] == 0
                        and vals[1] == 0
                        and (rel, var_name) not in LARGE_OCR_ALLOWLIST
                        and (rel, ocr_label or '') not in LARGE_OCR_ALLOWLIST
                    ):
                        errors.append(
                            f'{rel}:{node.lineno}: full-frame `{fname}((0, 0, ...))` is forbidden; '
                            f'use `.webp` `Asset` templates or crop tightly to the dynamic text region.'
                        )
    return errors


def run_all_checks(root: pathlib.Path = PROJECT_ROOT) -> List[str]:
    return (
        check_click_button_in_appear(root)
        + check_no_sleep_in_tasks(root)
        + check_box_coordinates(root)
        + check_forbidden_attr_typos(root)
        + check_ocr_discipline(root)
    )


def main() -> int:
    errors = run_all_checks(PROJECT_ROOT)
    if errors:
        print(f'APC static guards FAILED ({len(errors)} issue(s)):', file=sys.stderr)
        for err in errors:
            print(f'  - {err}', file=sys.stderr)
        return 1
    print(
        'APC static guards passed: 0 ClickButton->appear bugs, 0 forbidden sleeps in tasks/, '
        '0 invalid boxes, 0 OCR discipline violations.'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
