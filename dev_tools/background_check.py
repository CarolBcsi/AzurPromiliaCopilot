"""
Does a template or a detector see its thing whatever is BEHIND it?

    python -m dev_tools.background_check                          # everything against the list of known ones
    python -m dev_tools.background_check MENU_BACK assets/login   # these templates, their score on every scene
    python -m dev_tools.background_check MENU_BACK --pictures collection    # measured on real screenshots
    python -m dev_tools.background_check --write                  # drop the lines of the list that are not needed

White text and icons without a panel of their own have a scene, a film or changing art behind them. A template cut there
holds that background, a threshold tuned there holds its light, and both fail at another place or time of day.

Templates: every one that is matched without its color (match_template_luma, _white, _glyph, _luma_glyph: "the
background changes") has its glyph put on the five SCENES and is matched the way its asset declares. It has to be found
on all of them and on none of the bare scenes. The other ones declare an opaque background and are not tried: nobody can
tell from one picture whether that is true, look at the page, or use --pictures.

Detectors: every function in tasks/ and module/ that counts or compares pixels itself (PIXEL_OPS and a threshold) has a
case in CASES, the thing cut out of a screenshot and put on the scenes, or a line on the list.

background_list.txt holds the known ones with the reason. tests/base/test_background.py fails for a new one that is not
on it and for a line that is not needed any more. The way to choose is in docs/DEVELOPMENT.md, 按背景选识别方法.
"""
import argparse
import ast
import importlib
import os
import re
import sys
from collections import namedtuple
from functools import lru_cache
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from alasio.assets.template import Asset  # noqa: E402
from alasio.base.image.imfile import image_load  # noqa: E402

from dev_tools.match_matrix import iter_asset_folders, iter_images  # noqa: E402
from module.base.button import TemplateState, least_channel  # noqa: E402

LIST_FILE = os.path.join(ROOT, 'dev_tools', 'background_list.txt')

# Real scenes without any UI on them: file in collection/, area, light. The template lies in the middle. The ones that
# most are lost on first
SCENES = {
    'sky': ('base/jp_loading_sky.webp', (0, 60, 540, 640), .86),
    'purple': ('kibo/plate_world_pink.webp', (330, 60, 860, 500), 1.),
    'flowers': ('map/control/hud_on_foot_flowers.webp', (170, 480, 560, 700), 1.),
    'meadow': ('combat/windup_far.webp', (0, 330, 560, 640), 1.),
    'night': ('base/world_night.webp', (180, 330, 560, 620), 1.),
}
# Room around the template, and around the bare scene it must not be found on
MARGIN = 8
MARGIN_BARE = 60
# Methods that say "the background changes"
SCENE_METHODS = ('match_template_luma', 'match_template_white', 'match_template_glyph', 'match_template_luma_glyph')
# A similarity this close to the one that is asked for is neither found nor lost
CLOSE = 0.002
# More light than this is no glyph but a light page or a light icon
GLYPH_SHARE = 0.6

# What the reasons on the list mean. Only the first ones are weak spots, their number may only fall
TEMPLATE_KINDS = {
    'weak': 'the background behind it changes on the screenshots we have, and it is lost on some scenes',
    'once': 'lost on some scenes, only one or two screenshots of it to tell whether its background changes',
    'gap': 'lost on some scenes, but its similarity lies between the lowest of it on all backgrounds seen and the '
           'highest of anything else, both numbers in the note',
    'unmatched': 'nothing looks for it by its picture: only its place is tapped, or a detector takes the picture',
    'panel': 'lost on some scenes, but it had the same background on all screenshots, a panel of its own',
    'dark': 'no white glyph: dark text or a colored icon, the scenes cannot be tried',
}
DETECTOR_KINDS = {
    'weak': 'depends on the background, known to miss or to see things on some scenes',
    'scene': 'looks at things over the scene, not tried on the scenes yet',
    'measured': 'looks at things over the scene, compared with what is on real screenshots of many places, in the note',
    'panel': 'looks at an opaque page or panel',
    'data': 'no screenshot: templates, tables, routes, or a picture it made itself',
}
WEAK_KINDS = ('weak', 'once', 'scene')


@lru_cache(maxsize=None)
def load(file):
    image = image_load(os.path.join(ROOT, 'collection', file))
    image.setflags(write=False)
    return image


@lru_cache(maxsize=None)
def scene(name):
    """
    Returns:
        np.ndarray: The scene of that name
    """
    file, (x1, y1, x2, y2), light = SCENES[name]
    return cv2.convertScaleAbs(load(file)[y1:y2, x1:x2], alpha=light)


def scene_of_size(name, width, height):
    """
    Returns:
        np.ndarray: A copy of the middle of the scene, mirrored outwards if it is not large enough
    """
    image = scene(name)
    h, w = image.shape[:2]
    down, right = max(height - h, 0), max(width - w, 0)
    if down or right:
        # Not cv2.copyMakeBorder(): one reflection is not enough for a full screen
        image = np.pad(image, ((0, down), (0, right), (0, 0)), mode='symmetric')
        h, w = image.shape[:2]
    y, x = (h - height) // 2, (w - width) // 2
    return image[y:y + height, x:x + width].copy()


def paste(image, background, glyph=None):
    """
    Args:
        image (np.ndarray): What to put on the background, of the same size
        background (np.ndarray):
        glyph (np.ndarray): Its light, see TemplateState.image_glyph. None: all of the image, an opaque thing

    Returns:
        np.ndarray: The image on the background, see-through where it has no light
    """
    if glyph is None:
        return image.copy()
    top = max(float(np.percentile(glyph, 97)), 1.)
    share = np.minimum(glyph / (top * .8), 1)[..., None]
    return (image * share + background * (1 - share)).astype(np.uint8)


# ---------------------------------------------------------------------------------------------------- templates


def iter_templates():
    """
    Yields:
        TemplateState: Every template of every asset, .key is its file without assets/ and .webp
    """
    for folder in iter_asset_folders([], everything=True):
        module = importlib.import_module(folder.replace('/', '.') + '.asset')
        for asset in vars(module).values():
            if not isinstance(asset, Asset):
                continue
            templates = asset._template_lambda
            for template in (templates if type(templates) is tuple else templates()):
                state = TemplateState(asset, template)
                state.key = state.file.removeprefix('assets/').removesuffix('.webp')
                yield state


def has_glyph(state):
    """
    Returns:
        bool: If the template is a white glyph on something darker, so that it can be cut out
    """
    glyph = state.image_glyph[0]
    return bool(glyph.any()) and float((glyph > 0).mean()) < GLYPH_SHARE


def check_template(state, first=False):
    """
    Args:
        state (TemplateState):
        first (bool): True to stop at the first scene it is lost on

    Returns:
        dict[str, tuple[bool, float, bool]]: {scene: (found on it, similarity, found on the bare scene)}
    """
    glyph = state.image_glyph[0].astype(np.float32)
    image = state.image
    height, width = image.shape[:2]
    out = {}
    for name in SCENES:
        canvas = scene_of_size(name, width + 2 * MARGIN, height + 2 * MARGIN)
        inside = canvas[MARGIN:MARGIN + height, MARGIN:MARGIN + width]
        inside[:] = paste(image, inside, glyph)
        result = state.match(canvas, search=(0, 0, canvas.shape[1], canvas.shape[0]))
        out[name] = bool(result), float(result.similarity), False
        if first and result.similarity < state.similarity - CLOSE:
            return out
    if not all(found for found, _, _ in out.values()):
        # Lost already, the other half of the time is saved
        return out
    for name, (found, score, _) in out.items():
        bare = scene_of_size(name, width + 2 * MARGIN_BARE, height + 2 * MARGIN_BARE)
        ghost = state.match(bare, search=(0, 0, bare.shape[1], bare.shape[0]))
        out[name] = found, score, bool(ghost)
    return out


def template_faults():
    """
    Returns:
        tuple[dict[str, str], set[str]]: {template: what is wrong with it} of the templates that are not proof against
            the background, and the ones too close to their similarity to tell: another CPU rounds otherwise
    """
    faults, close = {}, set()
    for state in iter_templates():
        if state.method not in SCENE_METHODS:
            continue
        if not has_glyph(state):
            faults[state.key] = 'no white glyph'
        else:
            scores = check_template(state, first=True)
            if abs(min(score for _, score, _ in scores.values()) - state.similarity) < CLOSE:
                close.add(state.key)
            lost = [f'{name} {score:.2f}' for name, (found, score, _) in scores.items() if not found]
            ghosts = [name for name, (_, _, ghost) in scores.items() if ghost]
            wrong = (['lost: ' + ', '.join(lost)] if lost else []) + (
                ['seen where it is not: ' + ', '.join(ghosts)] if ghosts else [])
            if wrong:
                faults[state.key] = '; '.join(wrong)
        state.release()
    return faults, close


# ---------------------------------------------------------------------------------------------------- detectors

# A function that works on pixels itself
PIXEL_OPS = re.compile(
    r'\b(inRange|connectedComponents|findContours|cvtColor|matchTemplate|filter2D|HoughCircles|Canny'
    r'|least_channel|white_mask)\b'
    r'|\.(sum|mean|max|min|any|all|std)\(axis|np\.(flatnonzero|convolve|argmax|count_nonzero)\b')
# Two pictures compared with each other: if it is another one, or she moved. Nothing is looked for in it
ANOTHER_PICTURE = re.compile(r'np\.count_nonzero\(cv2\.absdiff\([^()]*\)\.max\(axis=2\) > \d+\)')
THRESHOLD = re.compile(r'[<>]=?\s*-?\.?\d')
# The rounds of the minigames are counted by file, each reads its own board
BY_FILE = 'tasks/explore/minigames/'


@lru_cache(maxsize=None)
def detectors(folders=('tasks', 'module')):
    """
    Returns:
        dict[str, int]: {file:function: 1}, and {file: number of functions without a case} for BY_FILE
    """
    found = {}
    for folder in folders:
        for path, _, files in sorted(os.walk(os.path.join(ROOT, folder))):
            for file in sorted(files):
                if not file.endswith('.py'):
                    continue
                full = os.path.join(path, file)
                key = os.path.relpath(full, ROOT).replace(os.sep, '/')
                with open(full, encoding='utf-8') as f:
                    names = detectors_of(f.read())
                if key.startswith(BY_FILE):
                    names = [name for name in names if f'{key}:{name}' not in CASES]
                    if names:
                        found[key] = len(names)
                else:
                    found.update((f'{key}:{name}', 1) for name in names)
    return found


def detectors_of(source):
    """
    Args:
        source (str): Of a module

    Returns:
        list[str]: Its functions that count or compare pixels, methods as Class.method
    """
    if not PIXEL_OPS.search(source):
        return []
    lines = source.splitlines()
    names = []

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                walk(child, f'{prefix}{child.name}.')
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = ANOTHER_PICTURE.sub('', '\n'.join(lines[child.lineno - 1:child.end_lineno]))
                if PIXEL_OPS.search(body) and THRESHOLD.search(body):
                    names.append(prefix + child.name)

    walk(ast.parse(source), '')
    return names


# run: called with a screenshot
# picture, area: where the thing is, in collection/. None: only the bare scenes are tried
# glyph: only its parts lighter than this are put on the scenes. None: the area as it is, an opaque thing
# want: what run() must say, None for what it says on the picture itself
# nothing: what it may say on the bare scenes, () for anything
Case = namedtuple('Case', 'run picture area glyph want nothing')


def case(run, picture=None, area=None, glyph=None, want=None, nothing=(None, False, 0, '', [], ())):
    return Case(run, picture, area, glyph, want, nothing)


def on_screen(module, cls, method):
    """
    Returns:
        callable: Calls the method of a UI class on a screenshot, without a config or a device
    """
    def run(image):
        ui_class = getattr(importlib.import_module(module), cls)
        ui = ui_class.__new__(ui_class)
        ui.interval_timer = {}
        ui.device = SimpleNamespace(image=image, stuck_record_add=lambda button: None)
        return getattr(ui, method)()
    return run


def function(module, name, *args, read=lambda value: value):
    def run(image):
        return read(getattr(importlib.import_module(module), name)(image, *args))
    return run


# {detector: its cases}. A name without a line in the scan is welcome as well, e.g. one that uses a template
CASES = {
    'tasks/kibo/catch.py:KiboCatchUI.is_rate_shown': [
        case(on_screen('tasks.kibo.catch', 'KiboCatchUI', 'is_rate_shown'),
             'kibo/lock_4of5.webp', (628, 316, 652, 336), glyph=60, want=True)],
    'tasks/combat/state.py:hp_bar_ratio': [
        # Only asked after is_hp_bar(), whatever it says on a scene without a bar
        case(function('tasks.combat.state', 'hp_bar_ratio'),
             'combat/hud_auto_on.webp', (490, 646, 790, 662), nothing=()),
        case(function('tasks.combat.state', 'hp_bar_ratio'),
             'combat/hp_blue.webp', (490, 646, 790, 662), nothing=())],
    'tasks/combat/state.py:CombatState.is_hp_bar': [
        case(on_screen('tasks.combat.state', 'CombatState', 'is_hp_bar'),
             'combat/hud_auto_on.webp', (490, 646, 790, 662), want=True)],
    'tasks/combat/boss_catch.py:boss_bar': [
        case(function('tasks.combat.boss_catch', 'boss_bar'), 'combat/field_elite.webp', (400, 40, 860, 80)),
        case(function('tasks.combat.boss_catch', 'boss_bar'), 'combat/boss_bars.webp', (400, 40, 860, 80))],
    'tasks/combat/enemy.py:enemy_bars': [case(function('tasks.combat.enemy', 'enemy_bars'))],
    'tasks/combat/enemy.py:elite_bars': [case(function('tasks.combat.enemy', 'elite_bars'))],
    'tasks/combat/enemy.py:_elite_bar': [case(function('tasks.combat.enemy', 'elite_bars'))],
    'tasks/combat/enemy.py:_star_bars': [case(function('tasks.combat.enemy', 'elite_bars', True))],
    'tasks/combat/enemy.py:red_bars': [case(function('tasks.combat.enemy', 'red_bars'))],
    'tasks/combat/enemy.py:_pointers': [
        # The templates of enemy_pointers(). A shape of white alone is lost on the lightest sky, this one has its shadow
        case(function('tasks.combat.enemy', 'enemy_pointers', read=bool),
             'combat/scan_fight_12.webp', (153, 430, 194, 471), glyph=60, want=True)],
    'tasks/combat/enemy.py:is_battle_banner': [case(function('tasks.combat.enemy', 'is_battle_banner'))],
    'tasks/combat/team.py:CombatTeam.team_side_slots': [
        case(on_screen('tasks.combat.team', 'CombatTeam', 'team_side_slots'),
             'combat/hud_auto_on.webp', (1212, 180, 1244, 284), nothing=([None, None],))],
    'tasks/combat/team.py:CombatTeam.team_side_hp': [
        case(on_screen('tasks.combat.team', 'CombatTeam', 'team_side_hp'), nothing=([None, None],))],
    'tasks/combat/controller.py:count_elemental_marks': [
        case(function('tasks.combat.controller', 'count_elemental_marks'))],
    'tasks/map/control/lockon.py:is_lockon_active': [case(function('tasks.map.control.lockon', 'is_lockon_active'))],
    'tasks/freebies/journey.py:JourneyReward.journey_claimable_row': [
        case(on_screen('tasks.freebies.journey', 'JourneyReward', 'journey_claimable_row'))],
    'tasks/base/guide.py:is_dimmed': [case(function('tasks.base.guide', 'is_dimmed'))],
    'tasks/explore/panel.py:find_claimable_explore_reward_card': [
        case(function('tasks.explore.panel', 'find_claimable_explore_reward_card'))],
    # With the lines drawn on the same scenes in tests/explore/test_action_rows.py
    'tasks/explore/minigames/monument.py:outlined_object': [
        case(function('tasks.explore.minigames.monument', 'outlined_object'))],
    'tasks/explore/minigames/monument.py:_behind_dots': [
        case(function('tasks.explore.minigames.monument', '_behind_dots'), nothing=(False,))],
    # With the banner drawn on three grounds in tests/explore/test_minigame_photo.py
    'tasks/explore/minigames/photo.py:photo_found': [
        case(function('tasks.explore.minigames.photo', 'photo_found'))],
    'tasks/freebies/notice.py:red_dots': [
        case(function('tasks.freebies.notice', 'red_dots', (0, 0, 1280, 720)))],
    'tasks/kibo/plate.py:kibo_level_plates': [
        # The 「Lv.」 in its box, away from the plate that is on one of the scenes
        case(function('tasks.kibo.plate', 'kibo_level_plates', (300, 200, 700, 450), read=bool),
             'kibo/plate_never_caught.webp', (296, 314, 366, 342), want=True)],
    'tasks/kibo/special_plate.py:special_plates': [
        case(function('tasks.kibo.special_plate', 'special_plates'))],
    # A clover without a hole. Grass is as green, but shows no number
    'tasks/kibo/box_inspector.py:kibo_affinity': [
        case(function('tasks.kibo.box_inspector', 'kibo_affinity'),
             'kibo/box_locks.webp', (1213, 358, 1263, 404), want=1)],
    'tasks/kibo/progress.py:lock_progress': [case(function('tasks.kibo.progress', 'lock_progress'))],
    # With the keys drawn on the same scenes in tests/device/test_gamepad.py
    'module/device/gamepad.py:is_key': [
        case(function('module.device.gamepad', 'is_world_pad'), nothing=(False,)),
        case(function('module.device.gamepad', 'is_page_pad'), nothing=(False,))],
}


@lru_cache(maxsize=None)
def full_screen(name):
    return scene_of_size(name, 1280, 720)


def check_detector(name):
    """
    Returns:
        list[str]: What the cases of this detector get wrong
    """
    wrong = []
    for run, picture, area, glyph, want, nothing in CASES[name]:
        if picture:
            image = load(picture)
            want = run(image) if want is None else want
            x1, y1, x2, y2 = area
            piece = image[y1:y2, x1:x2]
        for scene_name in SCENES:
            canvas = full_screen(scene_name).copy()
            seen = run(canvas) if nothing else None
            if nothing and not any(type(seen) is type(value) and seen == value for value in nothing):
                wrong.append(f'{scene_name}: {seen!r} on the bare scene')
            if picture:
                inside = canvas[y1:y2, x1:x2]
                inside[:] = paste(piece, inside, None if glyph is None else light_above(piece, glyph))
                # Another picture: what was found on the last one is kept for it (module/base/once.py)
                seen = run(canvas.copy())
                if not (seen == want or isinstance(want, float) and abs(seen - want) <= .02):
                    wrong.append(f'{scene_name}: {seen!r} instead of {want!r} ({picture})')
    return wrong


def light_above(image, floor):
    """
    Returns:
        np.ndarray: The light of the white parts of a cut of a screenshot, as TemplateState.image_glyph
    """
    return cv2.subtract(least_channel(image), floor).astype(np.float32)


def detector_faults():
    """
    Returns:
        dict[str, str]: {detector: what is wrong} of the ones without a case, and with one that fails
    """
    faults = {}
    for name, count in detectors().items():
        if name not in CASES:
            faults[name] = f'{count} functions without a case' if count > 1 else 'no case in CASES'
    for name in CASES:
        wrong = check_detector(name)
        if wrong:
            faults[name] = '; '.join(wrong)
    return faults


# ---------------------------------------------------------------------------------------------------- list


def read_list():
    """
    Returns:
        dict[str, tuple[str, int, str]]: {name: (kind, number of functions of a file, note)}
    """
    known = {}
    with open(LIST_FILE, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            kind, name, *note = line.split(maxsplit=2)
            name, _, count = name.partition('*')
            known[name] = kind, int(count or 1), ''.join(note)
    return known


def compare():
    """
    Returns:
        tuple[dict[str, str], set[str]]: The faults that are not on the list, the names on it that are none
    """
    known = read_list()
    counts = detectors()
    templates, close = template_faults()
    faults = {**templates, **detector_faults()}
    new = {name: text for name, text in faults.items()
           if name not in close and (name not in known or counts.get(name, 1) > known[name][1])}
    gone = {name for name, (_, count, _) in known.items()
            if name not in close and (name not in faults or counts.get(name, count) < count)}
    return new, gone


def report(new, gone):
    """
    Args:
        new, gone: See compare()

    Returns:
        str: All there is to do in one go, a renamed detector as one thing. Empty if the list is right
    """
    new, gone = dict(new), set(gone)
    text = []
    for name in sorted(gone):
        file = name.partition(':')[0]
        renamed = [other for other in new if ':' in name and other.partition(':')[0] == file]
        if len(renamed) == 1 and sum(other.partition(':')[0] == file for other in gone) == 1:
            text.append(f'改名: 把 {name} 那一行的名字改成 {renamed[0]}')
            gone.discard(name)
            del new[renamed[0]]
    if new:
        known = read_list()
        text.append('换个背景就认不出、会认错，或者没人试过。先看 docs/DEVELOPMENT.md 的“按背景选识别方法”，能改就改；'
                    '确实改不了的，在 dev_tools/background_list.txt 里加下面这些行，写上原因'
                    '（模板加在 # Templates 下面，函数加在 # Detectors 下面，放在同类的行旁边，'
                    '类别的意思写在各段开头）：')
        for name, fault in sorted(new.items()):
            count = detectors().get(name, 1)
            kind = known[name][0] if name in known else 'weak' if name in CASES else 'scene' if '.py' in name else (
                'dark' if fault == 'no white glyph' else 'once')
            line = f'{kind} {name}{f"*{count}" if count > 1 else ""}'
            text.append(f'    {line} 原因    <- {fault}{"（这一行已经有了，只改数字）" if name in known else ""}')
    if gone:
        text.append('不再需要的行，运行 python -m dev_tools.background_check --write 去掉：')
        text += [f'    {name}' for name in sorted(gone)]
    return '\n'.join(text)


def write_list():
    """Drop the lines that are not needed, lower the numbers. A new one is added by hand, with its reason"""
    counts = detectors()
    _, gone = compare()
    out = []
    with open(LIST_FILE, encoding='utf-8') as f:
        for line in f:
            name = line.split()[1] if line.strip() and not line.startswith('#') else ''
            bare = name.partition('*')[0]
            if bare in gone:
                if bare not in counts or bare in CASES:
                    continue
                count = counts[bare]
                line = line.replace(name, bare if count == 1 else f'{bare}*{count}')
            out.append(line)
    with open(LIST_FILE, 'w', encoding='utf-8', newline='\n') as f:
        f.writelines(out)
    print(f'{len(gone)} lines dropped or lowered')


# ---------------------------------------------------------------------------------------------------- command line


def print_templates(states):
    known = read_list()
    for state in states:
        kind = known.get(state.key, ('',))[0]
        print(f'{state.key}  {state.method}, similarity {state.similarity}{", on the list: " + kind if kind else ""}')
        if not has_glyph(state):
            print('    no white glyph to put on a scene')
            continue
        for name, (found, score, ghost) in check_template(state).items():
            bare = '  AND ON THE BARE SCENE' if ghost else ''
            print(f'    {name:8} {"found" if found else "LOST "} {score:.2f}{bare}')
        methods = {'luma': state.match_template, 'white': state.match_template_white,
                   'glyph': state.match_template_glyph}
        worst = {name: min(method(*on_scene(state, scene_name)).similarity for scene_name in SCENES)
                 for name, method in methods.items()}
        print('    worst scene by method: ' + ', '.join(f'{name} {score:.2f}' for name, score in worst.items()))


def on_scene(state, name):
    height, width = state.image.shape[:2]
    canvas = scene_of_size(name, width + 2 * MARGIN, height + 2 * MARGIN)
    inside = canvas[MARGIN:MARGIN + height, MARGIN:MARGIN + width]
    inside[:] = paste(state.image, inside, state.image_glyph[0].astype(np.float32))
    return canvas, None, (0, 0, canvas.shape[1], canvas.shape[0])


def print_pictures(states, paths):
    """
    Real screenshots: where the declared method and the glyph do not agree. One of them is wrong there, look at it
    """
    seen, differ = dict.fromkeys(range(len(states)), 0), 0
    for name, path in iter_images(paths):
        image = image_load(path)
        if image.shape[:2] != (720, 1280):
            continue
        for i, state in enumerate(states):
            result, glyph = state.match(image), state.match_template_glyph(image)
            seen[i] += bool(result)
            if bool(result) != bool(glyph):
                differ += 1
                print(f'{state.key}: {"" if result else "not "}found ({result.similarity:.2f}), '
                      f'by its glyph {glyph.similarity:.2f}  {name}')
    for i, state in enumerate(states):
        print(f'{state.key}: found on {seen[i]}')
    print(f'{differ} pictures to look at')


def main():
    parser = argparse.ArgumentParser(prog='python -m dev_tools.background_check')
    parser.add_argument('names', nargs='*', help='assets (MENU_BACK) or folders (assets/login). Default: all')
    parser.add_argument('--pictures', nargs='+', help='screenshots or folders, 1280x720')
    parser.add_argument('--write', action='store_true', help='drop the lines of the list that are not needed')
    args = parser.parse_args()
    if args.write:
        return write_list()
    if args.names:
        names = [name.replace('\\', '/').strip('/').removeprefix('assets/') for name in args.names]
        states = [state for state in iter_templates() if any(
            name in (state.key, state.key.rpartition('/')[2].partition('.')[0]) or state.key.startswith(name + '/')
            for name in names)]
        if not states:
            parser.error('no such template')
        if args.pictures:
            return print_pictures(states, args.pictures)
        return print_templates(states)
    if args.pictures:
        parser.error('--pictures needs names')
    new, gone = compare()
    print(report(new, gone) or 'Everything is proof against the background, or on the list')
    return 1 if new or gone else 0


if __name__ == '__main__':
    sys.exit(main())
