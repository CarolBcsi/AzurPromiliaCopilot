"""
Print the table of tasks/explore/minigames/altar_pillars.py from the challenge files of the game
(Config/World/Playable/Item/playable_<id>.asset, saved as JSON): the blueprint parameters of the spawners 6021530 and
6040900, the angles their rings start with (RinitValue0..2), the angle of a press (Rvalue, Rdir 1 is up), the rings a
button turns (LinkageRelationshipDict) and where they have to stand (CompleteRotationAngleStr, 0 for all of them).

    python -m dev_tools.altar_pillars_extract FOLDER
"""
import argparse
import json
import re
from pathlib import Path


def params(text):
    return dict(part.split('#', 1) for part in (text or '').split('|') if '#' in part)


def pillars(folder):
    """
    Yields:
        tuple: challenge, index of the object, (angles of the rings, angle of a press, rings by button)
    """
    for path in sorted(Path(folder).glob('playable_*.json')):
        match = re.match(r'playable_(\d+)\.', path.name)
        data = json.loads(path.read_text(encoding='utf-8'))
        for idx, obj in enumerate(data.get('objects') or ()):
            text = params(obj.get('overrideBlueprintStringParam'))
            if 'LinkageRelationshipDict' not in text:
                continue
            numbers = params(obj['overrideBlueprintIntParam'])
            if any(int(goal.split(':')[1]) for goal in text['CompleteRotationAngleStr'].split(',')):
                raise ValueError(f'{path.name} object {idx}: a ring has its place at another angle than 0')
            links = dict(part.split(':') for part in text['LinkageRelationshipDict'].split('-'))
            yield int(match[1]), idx, (tuple(int(numbers[f'RinitValue{ring}']) for ring in range(3)),
                                       int(numbers['Rvalue']) * int(numbers['Rdir']),
                                       tuple(tuple(int(r) for r in links[str(b)].split(',')) for b in range(3)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder')
    for child, idx, pillar in pillars(parser.parse_args().folder):
        print(child, idx, *pillar)
