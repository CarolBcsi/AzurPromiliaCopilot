"""Chinese step names of logger.hr() for the 当前运行 card of the GUI (issue #52)."""
import ast
import itertools
import re
from pathlib import Path

from module.base.steps import STEPS, step_text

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
                    for title in _variants(node.args[0]):
                        titles.setdefault(title, f'{path.relative_to(ROOT)}:{node.lineno}')
    return titles


def test_every_title_has_a_step_name():
    # a title with English words needs its Chinese name in module/base/steps.py STEPS
    missing = [f'{where}: {title!r}' for title, where in hr_titles().items()
               if re.search('[A-Za-z]', title) and title not in STEPS]
    assert not missing, 'Add these logger.hr() titles to STEPS:\n' + '\n'.join(missing)


def test_step_text():
    assert step_text('Home collect') == '家园：一键收取'
    assert step_text('Collect HOME_COLLECT') == '收取 家园收获篮'
    assert step_text('UI goto page_home') == '前往 家园'
    assert step_text('Activity weekly') == '活跃度：周常'
    # the most literal title wins
    assert step_text('Stroll 新芽山谷 leg 3/12') == '逛街：新芽山谷 第 3/12 段'
    assert step_text('Stroll 新芽山谷') == '逛街：新芽山谷'
    assert step_text('塑流圜影 Lv.70 (2 teams)') == '日渡尘影：塑流圜影 Lv.70（2 队）'
    # a value the Chinese name leaves out
    assert step_text('Shop scan MALL_GRID') == '商店：查看货架'
    # unknown titles are shown as they are
    assert step_text('Something new') == 'Something new'
    assert step_text('入门训练 基础移动') == '入门训练 基础移动'


def test_install_logs_the_step(monkeypatch):
    from alasio.logger import logger

    from module.base import steps
    lines = []
    monkeypatch.setattr(logger, 'hr', lambda title, level=3, **kwargs: lines.append(('hr', title, level)))
    monkeypatch.setattr(logger, 'info', lambda text, **kwargs: lines.append(('info', text)))
    steps.install()
    logger.hr('Home collect', level=1)
    logger.hr('UI goto page_home')
    logger.hr('Task', level=0)
    assert lines == [
        ('hr', 'Home collect', 1), ('info', '[Step1] 家园：一键收取'),
        ('hr', 'UI goto page_home', 3), ('info', '[Step3] 前往 家园'),
        ('hr', 'Task', 0),
    ]
    # once only
    steps.install()
    logger.hr('Home collect', level=1)
    assert len(lines) == 7
