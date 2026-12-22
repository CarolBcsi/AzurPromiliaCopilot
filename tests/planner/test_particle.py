import tasks.planner.particle as particle
from module.config.config_file import ConfigFile
from tasks.planner.model import CharacterState, Need, Plan, StarState, Targets

NOW = 2_000_000


STAR = StarState(rank=3, slotted=(True,) * 5)


def plan(amounts, star=STAR, age=0):
    needs = [Need(item=('currency', c), amount=n, owner=o, part='star') for o, c, n in amounts]
    needs.append(Need(item=('currency', 2), amount=9000, owner='a', part='star'))
    return Plan(time=NOW - age, characters=[CharacterState(name='a', level=80, exp=0, star=star)], targets=[Targets()],
                needs=needs)


def held(**amounts):
    return {c: amounts.get(f'c{c}', 0) for c in particle.PARTICLES}


class TestParticleNeed:
    def need(self, monkeypatch, saved, amounts):
        monkeypatch.setattr(particle, 'plan_load', lambda config: saved)
        return particle.particle_need('x', amounts, now=NOW)

    def test_missing(self, monkeypatch):
        saved = plan([('a', 702, 500), ('b', 702, 300), ('a', 704, 100), ('b', 708, 40)])
        assert self.need(monkeypatch, saved, held(c702=200, c704=100)) == {702: 600, 708: 40}

    def test_nothing_needed(self, monkeypatch):
        assert self.need(monkeypatch, plan([('a', 702, 500)]), held(c702=500)) == {}

    def test_unknown(self, monkeypatch):
        monkeypatch.setattr(particle, 'particle_amounts', lambda config, now=None: None)
        saved = plan([('a', 702, 500)])
        assert self.need(monkeypatch, None, held()) is None
        assert self.need(monkeypatch, saved, None) is None
        assert self.need(monkeypatch, plan([('a', 702, 500)], age=4 * particle.DAY), held()) is None
        # 星赐 of the character unread: no need known is not no need
        assert self.need(monkeypatch, plan([], star=None), held()) is None

    def test_saved_amounts(self, monkeypatch, tmp_path):
        file = ConfigFile('x', 'particle', folder=str(tmp_path))
        monkeypatch.setattr(particle, 'ConfigFile', lambda config, name: file)
        assert particle.particle_amounts('x', now=NOW) is None
        file.save({'cap': 8000})
        assert particle.particle_amounts('x', now=NOW) is None
        file.save({'cap': 8000, 'amounts': {str(c): n for c, n in held(c702=5).items()}, 'read': NOW - 60})
        assert particle.particle_amounts('x', now=NOW) == held(c702=5)
        assert particle.particle_amounts('x', now=NOW + particle.DAY) is None
