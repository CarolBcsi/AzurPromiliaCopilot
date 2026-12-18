"""Names of the task steps for the 当前运行 card of the GUI (issue #52)."""
import ast
import itertools
import re
from pathlib import Path

from module.base.steps import INDEX_FILE, LANGS, STEPS, VALUES, step_index_text

ROOT = Path(__file__).resolve().parents[2]


def _variants(node):
    """
    Titles a logger.hr() argument can give, `{}` for a value; a conditional of two strings gives both
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _variants(node.body) + _variants(node.orelse)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append([value.value])
            elif isinstance(value.value, ast.IfExp) and _variants(value.value):
                parts.append(_variants(value.value))
            else:
                parts.append(['{}'])
        return [''.join(p) for p in itertools.product(*parts)]
    return []


def hr_titles():
    titles = {}
    for folder in ('tasks', 'module'):
        for path in sorted((ROOT / folder).rglob('*.py')):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == 'hr' and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == 'logger' and node.args):
                    level = 3
                    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                        level = node.args[1].value
                    for keyword in node.keywords:
                        if keyword.arg == 'level' and isinstance(keyword.value, ast.Constant):
                            level = keyword.value.value
                    if level == 0:
                        continue
                    for title in _variants(node.args[0]):
                        titles.setdefault(title, f'{path.relative_to(ROOT)}:{node.lineno}')
    return titles


def test_every_title_has_a_step_name():
    missing = [f'{where}: {title!r}' for title, where in hr_titles().items() if title not in STEPS]
    assert not missing, 'Add these logger.hr() titles to STEPS of module/base/steps.py:\n' + '\n'.join(missing)


def test_names():
    for table in (STEPS, VALUES):
        for key, names in table.items():
            assert len(names) == len(LANGS), key
            for name in names:
                assert name.strip(), key
    # a name takes no more values than its title gives
    for title, names in STEPS.items():
        for name in names:
            assert name.count('{}') <= title.count('{}'), (title, name)
    # the frontend matches the upper case titles of the log
    for table in (STEPS, VALUES):
        upper = [key.upper() for key in table]
        assert len(set(upper)) == len(upper)
    # a value is a whole word of a title, never a pattern
    for value in VALUES:
        assert re.fullmatch(r'\w+', value), value


def test_index_is_generated():
    # python -m module.config.gen writes it
    assert INDEX_FILE.read_text(encoding='utf-8') == step_index_text()
