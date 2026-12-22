"""dev_tools/check_fields.py without pyright: which classes and which of its hits count. The scan itself is a CI job"""
import ast

from dev_tools.check_fields import PROBE, PROBE_FILE, PROBE_HITS, data_classes, unknown_fields

SOURCES = {
    'tasks/home/keywords/classes.py': '''
@dataclass(repr=False, eq=False)
class HomeOrder(Keyword):
    level: int
''',
    'tasks/home/order.py': '''
class HomeOrder(UI):
    def run(self):
        self.config

class Home(HomeOrder):
    pass
''',
    'module/config/home/home_model.py': '''
class Home(a.GroupBase):
    Level: int = 1

class HomeRun(a.DashboardAmount):
    pass
''',
    'tasks/home/plan.py': '''
class Step(NamedTuple):
    a: int

@dataclasses.dataclass
class Plan:
    a: int
''',
}


def hit(file, line, cls, message='Cannot access attribute "x" for class "{}"\n  Attribute "x" is unknown'):
    return {'file': file, 'range': {'start': {'line': line - 1}}, 'message': message.format(cls)}


def hits(*rows):
    return [row[2] for row in unknown_fields({'generalDiagnostics': rows}, data_classes(SOURCES)[0])[0]]


def test_classes_with_known_fields():
    classes, errors = data_classes(SOURCES)
    assert not errors
    assert {name: [place[0] for place in places] for name, places in classes.items()} == {
        'HomeOrder': ['tasks/home/keywords/classes.py'],
        'Home': ['module/config/home/home_model.py'],
        'HomeRun': ['module/config/home/home_model.py'],
        'Step': ['tasks/home/plan.py'],
        'Plan': ['tasks/home/plan.py'],
    }


def test_instances_declared_again():
    text = SOURCES['tasks/home/keywords/classes.py'] + '    instances: ClassVar = {}\n'
    assert 'instances' in data_classes({'tasks/home/keywords/classes.py': text})[1][0]


def test_hits_on_data_count():
    file = 'tasks/home/sale.py'
    assert hits(hit(file, 9, 'HomeOrder'), hit(file, 9, 'type[HomeOrder]'), hit(file, 9, 'Home')) == [
        'HomeOrder', 'HomeOrder', 'Home']
    assert hits(hit(file, 9, 'ClickButton')) == []
    # A value of the wrong type is another matter
    assert hits(hit(file, 9, 'HomeOrder', message='Type "int" is not assignable to attribute "x" of class "{}"')) == []


def test_self_of_a_mixin_with_the_name_of_a_keyword():
    assert hits(hit('tasks/home/order.py', 4, 'HomeOrder*')) == []
    assert hits(hit('tasks/home/keywords/classes.py', 4, 'HomeOrder*')) == ['HomeOrder']


def test_probe():
    ast.parse(PROBE)
    assert len(PROBE_HITS) == 8
    assert data_classes({PROBE_FILE: PROBE})[0].keys() == {'CheckFieldsProbe'}
