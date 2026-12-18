"""
Generate tasks/kibo_skill/survey.py: the survey tasks of 星临图志 (iconography_task, iconography_level, pet).

Every codex species has a chain of 13081 tasks, 累计释放<kibo>主动战斗技能N次, next to its level (13051) and potential
(13052) or kibo affinity (13127) chains. Each task gives the species TASK_EXP survey exp, the survey levels pay 尤尼
(currency 2) and 源脉果. The tables are the same for every species; the generator stops if one differs, the task
would have to plan per species then.

Reads the raw tables of AzurPromiliaData (CN/tables); the data repo is not a runtime dependency, the generated module
is committed (docs/DATA.md).

    python -m dev_tools.codex_survey_extract --data /path/to/AzurPromiliaData
    python -m dev_tools.codex_survey_extract --data ... --check      # exit 1 if survey.py is outdated
"""
import argparse
import os
import sys
from collections import defaultdict

from dev_tools.affinity_extract import load, parse_reward, version

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = 'tasks/kibo_skill/survey.py'
# taskcondition type of the kibo active battle skill casts
CONDITION_SKILL = '13081'


def chain(rows, first):
    out = []
    task = first
    while task:
        row = rows[task]
        out.append(row)
        task = row['nextTaskId']
    return out


def generate(folder):
    tasks = load(folder, 'CN', 'iconography_task')
    levels = load(folder, 'CN', 'iconography_level')
    pets = load(folder, 'CN', 'pet')
    rows = {r['id']: r for r in tasks['rows']}

    tiers, exps, species = set(), set(), []
    for pet in pets['rows']:
        groups = [int(g) for g in str(pet.get('iconographyTaskId') or '').split('|') if g.strip()]
        for group in groups:
            steps = chain(rows, group)
            if steps[0]['taskcondition'].split('|')[0] != CONDITION_SKILL:
                continue
            tiers.add(tuple(int(s['taskcondition'].split('|')[2]) for s in steps))
            exps.update(s['taskAward'] for s in steps)
            species.append(pet['id'])
    if len(tiers) != 1 or len(exps) != 1:
        raise ValueError(f'Skill chains differ between species: {tiers} {exps}')

    by_species = defaultdict(dict)
    for row in levels['rows']:
        uni = sum(n for table, item, n in parse_reward(row['reward']) if table == 'currency' and item == 2)
        by_species[row['petid']][row['iconographyLevel']] = (row['exp'], uni)
    tables = {tuple(sorted(v.items())) for v in by_species.values()}
    if len(tables) != 1:
        raise ValueError(f'Survey levels differ between species: {len(tables)} tables')
    table = sorted(next(iter(tables)))
    # exp of a level is what it takes to reach the next one, the last level has 0
    level_exp = tuple(exp for _, (exp, _) in table if exp)
    level_uni = tuple(uni for _, (_, uni) in table)

    ids = sorted(species)
    species_lines = '\n'.join('    ' + ' '.join(f'{i},' for i in ids[k:k + 12]) for k in range(0, len(ids), 12))
    content = f'''# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.codex_survey_extract --data <AzurPromiliaData> ```
# Data: {version(folder)}

# Casts of the kibo's active battle skill each task of the chain asks for, 累计释放<kibo>主动战斗技能N次 (13081)
SKILL_TIERS = {next(iter(tiers))!r}
# Survey exp of one task, any chain
TASK_EXP = {next(iter(exps))}
# Survey exp from level 1, 2 ... to the next one
LEVEL_EXP = {level_exp!r}
# 尤尼 on reaching level 1, 2 ... (iconography_level reward, currency 2)
LEVEL_UNI = {level_uni!r}
# Species with a skill chain (pet ids)
SKILL_SPECIES = frozenset((
{species_lines}
))
'''
    return content, len(species)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', default=os.environ.get('APC_DATA_RAW'),
                        help='AzurPromiliaData root with CN/tables, default $APC_DATA_RAW')
    parser.add_argument('--check', action='store_true', help='only report if the generated file is outdated')
    args = parser.parse_args(argv)
    if not args.data:
        parser.error('--data is required')
    content, count = generate(args.data)
    path = os.path.join(ROOT, OUTPUT)
    old = open(path, encoding='utf-8').read() if os.path.exists(path) else None
    if old == content:
        print(f'{OUTPUT}: up to date, {count} species')
        return 0
    if args.check:
        print(f'{OUTPUT}: outdated')
        return 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    print(f'{OUTPUT}: written, {count} species')
    return 0


if __name__ == '__main__':
    sys.exit(main())
