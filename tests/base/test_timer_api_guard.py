"""Exercise the CI entry point against real and nonexistent Alasio Timer APIs."""
import textwrap

import pytest
from alasio.base.timer import Timer

from dev_tools import check_apc


def write_source(root, source):
    tasks = root / 'tasks'
    tasks.mkdir(exist_ok=True)
    path = tasks / 'timer_example.py'
    path.write_text(textwrap.dedent(source), encoding='utf-8')
    return path


@pytest.mark.parametrize('source', [
    '''
    from alasio.base.timer import Timer
    Timer(1).current()
    ''',
    '''
    from alasio.base.timer import Timer as Clock
    def run():
        deadline = Clock(1).start().reset()
        deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(deadline: Timer):
        deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    from typing import Optional
    def run(deadline: Optional[Timer] = None):
        if deadline is not None:
            deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    from typing import Optional as Maybe, Annotated, Union
    def run(first: Maybe[Timer], second: Annotated[Timer, 'seconds'], third: Union[Timer, None]):
        first.current()
    ''',
    '''
    from alasio.base.timer import Timer as Clock
    def run(deadline: 'Clock'):
        deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(factory):
        deadline: Timer = factory()
        deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    class Task:
        def __init__(self):
            self.deadline = Timer(1).start()
        def run(self):
            self.deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    class Task:
        deadline: Timer
        def run(self):
            self.deadline.current()
    ''',
    '''
    def run():
        from alasio.base.timer import Timer as Clock
        deadline = Clock.from_seconds(1).start()
        deadline.current()
    ''',
    '''
    import alasio.base.timer as timers
    timers.Timer(1).current()
    ''',
    '''
    from alasio.base.timer import Timer
    [Timer(1).current() for _ in range(3)]
    ''',
    '''
    from alasio.base.timer import Timer
    callback = lambda: Timer(1).current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run():
        def inner():
            Timer = object
        Timer(1).current()
    ''',
])
def test_ci_guard_rejects_nonexistent_timer_method(tmp_path, source):
    write_source(tmp_path, source)
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'tasks/timer_example.py:' in errors[0]
    assert 'Timer.current()' in errors[0]
    assert 'current_time()' in errors[0]


@pytest.mark.parametrize('source', [
    '''
    from alasio.base.timer import Timer
    def run(deadline: Timer):
        timeout = Timer(1).start().reset()
        return deadline.current_time() + timeout.current_count()
    ''',
    '''
    from alasio.base.timer import Timer
    class AbyssRotation:
        def current(self):
            return 0
    def run():
        deadline = Timer(1).start()
        deadline = AbyssRotation()
        return deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(Timer, deadline):
        return Timer(1).current() + deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run():
        from elsewhere import Timer
        return Timer(1).current()
    ''',
    '''
    from elsewhere import Timer
    Timer(1).current()
    ''',
    '''
    from alasio.base.timer import Timer
    class Timer:
        def current(self):
            return 0
    Timer().current()
    ''',
    '''
    from alasio.base.timer import Timer
    def first():
        deadline = Timer(1)
    def second(deadline):
        return deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    class First:
        def __init__(self):
            self.timer = Timer(1)
    class Second:
        def run(self):
            self.timer.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(rotation, condition):
        deadline = Timer(1)
        if condition:
            deadline = rotation
        return deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(rotation, condition):
        if condition:
            deadline = rotation
        else:
            deadline = Timer(1)
        return deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(rotations):
        deadline = Timer(1)
        for deadline in rotations:
            deadline.current()
        return deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(rotations):
        deadline = Timer(1)
        return [deadline.current() for deadline in rotations]
    ''',
    '''
    from alasio.base.timer import Timer
    from typing import List, Dict, Type, Union, Annotated
    def run(timers: list[Timer], mapping: dict[str, Timer], timer_type: type[Timer],
            old_timers: List[Timer], old_mapping: Dict[str, Timer], old_type: Type[Timer],
            uncertain: Union[Timer, object], metadata: Annotated[list[Timer], Timer]):
        timers.append(Timer(1))
        mapping.items()
        timer_type.mro()
        old_timers.append(Timer(1))
        old_mapping.items()
        old_type.mro()
        uncertain.current()
        metadata.append(Timer(1))
    ''',
    '''
    from alasio.base.timer import Timer
    def run(rotations):
        deadline = Timer(1)
        callback = lambda deadline: deadline.current()
        return [Timer(1).current() for Timer in rotations]
    ''',
])
def test_ci_guard_accepts_real_api_and_unrelated_current(tmp_path, source):
    write_source(tmp_path, source)
    assert check_apc.run_all_checks(tmp_path) == []


def test_guard_uses_installed_api_instead_of_a_typo_blacklist(tmp_path, monkeypatch):
    monkeypatch.setattr(Timer, 'new_public_api', lambda self: None, raising=False)
    write_source(tmp_path, '''
        from alasio.base.timer import Timer
        Timer(1).new_public_api()
        Timer(1).nonexistent_api()
    ''')
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'Timer.nonexistent_api()' in errors[0]


@pytest.mark.parametrize('annotation', [
    'Maybe[Timer]', 'Annotated[Timer, "seconds"]', 'Union[Timer, None]', 'typing.Optional[Timer]',
])
def test_explicit_timer_annotation_wrappers(tmp_path, annotation):
    write_source(tmp_path, f'''
        import typing
        from typing import Optional as Maybe, Annotated, Union
        from alasio.base.timer import Timer
        def run(deadline: {annotation}):
            deadline.current()
    ''')
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'Timer.current()' in errors[0]


def test_cli_entry_fails_on_invalid_timer_call(tmp_path, monkeypatch, capsys):
    write_source(tmp_path, '''
        from alasio.base.timer import Timer
        deadline = Timer(1).start()
        deadline.current()
    ''')
    monkeypatch.setattr(check_apc, 'PROJECT_ROOT', tmp_path)
    assert check_apc.main() == 1
    assert 'Timer.current()' in capsys.readouterr().err


@pytest.mark.parametrize('statement', [
    'def run(value=Timer(1).current()): pass',
    'def run(*, value=Timer(1).current()): pass',
    'callback = lambda value=Timer(1).current(): value',
    '@Timer(1).current()\ndef run(): pass',
    'def run(value: Timer(1).current()): pass',
    'def run() -> Timer(1).current(): pass',
    'value: Timer(1).current()',
    'class Task(Timer(1).current()): pass',
    'class Task(metaclass=Timer(1).current()): pass',
    '@Timer(1).current()\nclass Task: pass',
])
def test_definition_expressions_are_checked(tmp_path, statement):
    write_source(tmp_path, 'from alasio.base.timer import Timer\n' + statement)
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'Timer.current()' in errors[0]


def test_fully_qualified_timer_import_is_checked(tmp_path):
    write_source(tmp_path, '''
        import alasio.base.timer
        alasio.base.timer.Timer(1).current()
    ''')
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'Timer.current()' in errors[0]


def test_pep604_optional_timer_is_checked(tmp_path):
    write_source(tmp_path, '''
        from alasio.base.timer import Timer
        def run(deadline: Timer | None):
            deadline.current()
    ''')
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'Timer.current()' in errors[0]


def test_class_locals_do_not_shadow_module_timer_in_method_body(tmp_path):
    write_source(tmp_path, '''
        from alasio.base.timer import Timer
        class Task:
            Timer = object
            def run(self):
                Timer(1).current()
    ''')
    errors = check_apc.run_all_checks(tmp_path)
    assert len(errors) == 1, errors
    assert 'Timer.current()' in errors[0]


@pytest.mark.parametrize('statement', [
    '''
    from alasio.base.timer import Timer
    def run(deadline: Timer | object):
        deadline.current()
    ''',
    '''
    from alasio.base.timer import Timer
    def run(xs, Other):
        [(Timer := Other) for _ in xs]
        Timer().current()
    ''',
    '''
    from elsewhere import Timer
    class Task:
        from alasio.base.timer import Timer
        def run(self):
            Timer().current()
    ''',
    '''
    from alasio.base.timer import Timer
    class Task:
        from elsewhere import Timer
        def run(self, deadline: Timer):
            deadline.current()
    ''',
])
def test_uncertain_bindings_and_definition_scopes_are_not_guessed(tmp_path, statement):
    write_source(tmp_path, statement)
    assert check_apc.run_all_checks(tmp_path) == []


def test_original_world_explore_typo_is_rejected_by_ci_entry(tmp_path):
    source = (check_apc.PROJECT_ROOT / 'tasks/explore/collectibles.py').read_text(encoding='utf-8')
    assert 'limit.current_time()' in source
    write_source(tmp_path, source.replace('limit.current_time()', 'limit.current()'))
    errors = check_apc.run_all_checks(tmp_path)
    assert any('Timer.current()' in error for error in errors), errors


def test_repository_timer_api_is_valid():
    errors = check_apc.run_all_checks()
    assert not errors, '\n'.join(errors)
