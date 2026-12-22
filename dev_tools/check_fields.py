"""
Fields that do not exist, read from an object of the game data.

v0.4.11 stopped at the first sale of a home: `order.player_levels`, a field HomeOrder did not have. The tests used an
object of their own, and nothing else knows the fields. Pyright does, once Keyword.instances and find() say which class
they return (module/ocr/keyword.py). Of what it reports only the reads and writes of an unknown attribute count, and of
those only the ones on a class whose fields are all written down: Keyword, dataclass, NamedTuple, msgspec.Struct and the
groups of the config. The other 1,200 are mixins that use the class they are mixed into, lazy imports and Alasio.

    python -m dev_tools.check_fields            the whole project: 3 min on GitHub, 11 min and more on a small machine
    python -m dev_tools.check_fields tasks/home/sale.py tasks/shop      only what is reported for these
    python -m dev_tools.check_fields --all      the hits that do not count too

It needs Node: pyright is run by npx, always the version below. Each run also checks PROBE, a file with such mistakes,
and fails if one of them is not found: then the check has gone blind, e.g. because a type got lost.
"""
import argparse
import ast
import json
import pathlib
import re
import subprocess
import sys
import tempfile

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
PYRIGHT = '1.1.414'
# What is looked at. Tests fail by themselves, and the generated modules of keywords and assets only make objects
INCLUDE = ('apc.py', 'module', 'tasks', 'dev_tools')
GENERATED = re.compile(r'^(assets/|tasks/\w+/keywords/(?!classes\.py$))')
DATA_BASES = frozenset({'Keyword', 'NamedTuple', 'Struct'})
# The groups of the config, generated: every class in them
MODEL = re.compile(r'^module/config/\w+/\w+_model\.py$')
KEYWORD = 'module/ocr/keyword.py'
# The * is pyright's mark of the type of `self`
UNKNOWN = re.compile(r'attribute "(?P<attribute>\w+)" for class "(?:type\[)?(?:Self@)?(?P<cls>\w+)(?P<self>\*?)')

PROBE_FILE = 'tasks/check_fields_probe.py'
PROBE_CLASS = 'CheckFieldsProbe'
PROBE = f'''
from dataclasses import dataclass

from module.config.config import Config
from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class {PROBE_CLASS}(Keyword):
    level: int


def probe(config: Config):
    fine = {PROBE_CLASS}.find(1).level + {PROBE_CLASS}.instances[1].id
    {PROBE_CLASS}.find(1).lost_find
    {PROBE_CLASS}.all()[0].lost_all
    {PROBE_CLASS}.instances[1].lost_instances
    for row in {PROBE_CLASS}.instances.values():
        row.lost_values
    for row in {PROBE_CLASS}.find_all('a'):
        row.lost_find_all
    row = {PROBE_CLASS}.find_or_none('a')
    if row is not None:
        row.lost_find_or_none
    row = {PROBE_CLASS}.find_ocr('a')
    if row is not None:
        row.lost_find_ocr
    config.Crisis.lost_config
    return fine
'''
PROBE_HITS = frozenset(re.findall(r'\blost_\w+', PROBE))


def base_names(node):
    """
    Args:
        node (ast.ClassDef):

    Returns:
        set[str]: Last part of the names of its bases, 'Struct' of m.Struct
    """
    bases = {b.value if isinstance(b, ast.Subscript) else b for b in node.bases}
    return {b.attr if isinstance(b, ast.Attribute) else getattr(b, 'id', '') for b in bases}


def is_dataclass(node):
    for decorator in node.decorator_list:
        call = decorator.func if isinstance(decorator, ast.Call) else decorator
        if (call.attr if isinstance(call, ast.Attribute) else getattr(call, 'id', '')) == 'dataclass':
            return True
    return False


def data_classes(sources):
    """
    Args:
        sources (dict[str, str]): Text of each file

    Returns:
        tuple[dict[str, list[tuple[str, int, int]]], list[str]]: The classes that have all their fields written down:
            file, first and last line of each class of a name. Second, what is wrong with them
    """
    classes = [(file, node) for file, text in sources.items() if 'class ' in text
               for node in ast.walk(ast.parse(text)) if isinstance(node, ast.ClassDef)]
    data = {(file, node.lineno): node for file, node in classes
            if is_dataclass(node) or MODEL.match(file) or base_names(node) & DATA_BASES}
    # Keywords are dataclasses: a mixin with the name of one (HomeOrder) makes no keywords of its subclasses
    keywords, size = {'Keyword'}, 0
    while size != len(keywords):
        size = len(keywords)
        keywords |= {node.name for node in data.values() if base_names(node) & keywords}
    errors = [
        f'{file}:{line.lineno}: {node.name} declares `instances` again, which hides the type it has from Keyword: '
        f'delete the line'
        for (file, _), node in data.items() if base_names(node) & keywords
        for line in node.body
        if isinstance(line, ast.AnnAssign) and getattr(line.target, 'id', '') == 'instances'
        or isinstance(line, ast.Assign) and any(getattr(t, 'id', '') == 'instances' for t in line.targets)
    ]
    out = {}
    for (file, line), node in data.items():
        out.setdefault(node.name, []).append((file, line, node.end_lineno))
    return out, errors


def unknown_fields(report, classes):
    """
    Args:
        report (dict): Output of pyright --outputjson
        classes (dict): data_classes()

    Returns:
        tuple[list[tuple[str, int, str, str]], list[str]]: (file, line, class, attribute) of the hits that count, and
            the text of the others
    """
    hits, others = [], []
    for row in report['generalDiagnostics']:
        file, line, message = row['file'], row['range']['start']['line'] + 1, row['message']
        match = UNKNOWN.search(message)
        places = classes.get(match['cls'], ()) if match and 'is unknown' in message else ()
        # Pyright says no more than the name, and a task may have the name of its config group (Crisis) or of a keyword
        # (HomeOrder). Its hits are the ones on its own `self`: these count only inside the class that is data
        if match and match['self']:
            places = [p for p in places if p[0] == file and p[1] <= line <= p[2]]
        if places:
            hits.append((file, line, match['cls'], match['attribute']))
        else:
            others.append(f'{file}:{line}: {message.splitlines()[0]}')
    return hits, others


def run_pyright(folder, python=sys.executable):
    """
    Args:
        folder (pathlib.Path): Copy of the sources with a pyrightconfig.json
        python (str): Has the packages the sources import

    Returns:
        dict: Its report, the files relative to `folder`
    """
    out = subprocess.run(
        ['npx', '--yes', f'pyright@{PYRIGHT}', '--project', str(folder), '--pythonpath', python, '--outputjson'],
        cwd=folder, capture_output=True, text=True, encoding='utf-8', shell=sys.platform == 'win32')
    try:
        report = json.loads(out.stdout)
    except ValueError:
        raise SystemExit(f'pyright did not run (exit {out.returncode}):\n{out.stdout[-2000:]}\n{out.stderr[-2000:]}')
    for row in report['generalDiagnostics']:
        row['file'] = pathlib.Path(row['file']).resolve().relative_to(folder).as_posix()
    return report


def check(paths=(), show_all=False):
    """
    Args:
        paths (list[str]): Files or folders to report, () for INCLUDE

    Returns:
        int: Exit code
    """
    files = subprocess.run(['git', 'ls-files', '-z', '*.py'], cwd=PROJECT_ROOT, capture_output=True, text=True,
                           encoding='utf-8', check=True).stdout.split('\0')
    sources = {f: (PROJECT_ROOT / f).read_text(encoding='utf-8') for f in files
               if f and not f.startswith('tests/') and (PROJECT_ROOT / f).exists()}
    sources[PROBE_FILE] = PROBE
    classes, errors = data_classes(sources)
    with tempfile.TemporaryDirectory(prefix='apc_fields_') as folder:
        folder = pathlib.Path(folder).resolve()
        for file, text in sources.items():
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_text(text, encoding='utf-8')
        (folder / 'pyrightconfig.json').write_text(json.dumps({
            'include': [*(paths or INCLUDE), PROBE_FILE],
            'exclude': sorted(f for f in sources if GENERATED.match(f)),
            'pythonVersion': '3.13',
            'typeCheckingMode': 'off',
            'reportAttributeAccessIssue': 'error',
        }), encoding='utf-8')
        report = run_pyright(folder)
    hits, others = unknown_fields(report, classes)
    summary = report['summary']
    print(f'pyright {report["version"]}: {summary["filesAnalyzed"]} files in {summary["timeInSec"]} s, '
          f'{sum(map(len, classes.values()))} classes with known fields, {len(others)} other hits')
    if show_all:
        print('\n'.join(others))

    blind = PROBE_HITS - {hit[3] for hit in hits if hit[0] == PROBE_FILE}
    errors += [f'{PROBE_FILE}: {name} was not found, the check does not see such mistakes any more'
               for name in sorted(blind)]
    errors += [f'{file}:{line}: {cls} has no `{attribute}`' for file, line, cls, attribute in hits
               if file != PROBE_FILE]
    if errors:
        print(f'Unknown fields FAILED ({len(errors)}):')
        print('\n'.join(errors))
        return 1
    print('Unknown fields: none')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('paths', nargs='*')
    parser.add_argument('--all', action='store_true')
    options = parser.parse_args()
    sys.exit(check(options.paths, options.all))
