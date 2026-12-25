"""
Declarative YAML/JSON combat rotation engine for CombatController 2.0.

Strictly safe and declarative (YAML/JSON parsed exclusively via ``yaml.safe_load``,
ZERO ``eval`` / ``exec`` / arbitrary Python object construction). Every action,
condition, and swap target is validated against a closed allowlist before execution.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple, Union

import yaml

VALID_ACTIONS = frozenset({
    'attack',
    'hold_attack',
    'skill',
    'ultimate',
    'kibo_skill',
    'evade',
    'counter',
    'swap',
    'wait',
})

# telegraph_red: the wind-up of an attack to dodge (wind_up.py). telegraph_gold, an attack to parry, is not seen in
# fights yet: the gold ring of 星结合击 and big yellow numbers read the same
VALID_CONDITIONS = frozenset({
    'always',
    'ult_ready',
    'skill_ready',
    'kibo_ready',
    'not_hp_locked',
    'hp_locked',
    'telegraph_red',
    'telegraph_gold',
    'burst_window',
    'boss_broken',
    'mark_primed',
    'low_hp',
})

VALID_MODES = frozenset({'priority', 'sequence'})
VALID_SWAP_TARGETS = frozenset({'next', 'main', 'support', 1, 2, 3})
REACTIVE_CONDITIONS = frozenset({'telegraph_red', 'telegraph_gold'})

MAX_ROTATION_BYTES = 64 * 1024
MAX_ROTATION_STEPS = 64
MAX_DURATION_SECONDS = 30.0
MAX_COOLDOWN_SECONDS = 300.0


class RotationValidationError(ValueError):
    """Raised when a rotation schema is malformed, unsupported, or unsafe."""


@dataclass(frozen=True)
class RotationStep:
    """One validated declarative step inside a combat rotation profile."""
    action: str
    when: Tuple[str, ...] = ('always',)
    duration: float = 0.0
    cooldown: float = 0.0
    target: Optional[Union[str, int]] = None
    label: str = ''

    @property
    def is_reactive(self) -> bool:
        return any(cond in REACTIVE_CONDITIONS for cond in self.when)


@dataclass(frozen=True)
class RotationProfile:
    """A validated declarative combat rotation profile."""
    name: str
    steps: Tuple[RotationStep, ...]
    version: int = 1
    description: str = ''
    mode: str = 'priority'
    character: str = ''


@dataclass
class RotationState:
    """Snapshot of the current combat look evaluated against rotation conditions."""
    now: float = 0.0
    ult_ready: bool = False
    skill_ready: bool = False
    kibo_ready: bool = False
    hp_locked: bool = False
    telegraph: str = 'none'
    boss_broken: bool = False
    mark_primed: bool = False
    low_hp: bool = False
    active_slot: Optional[int] = None
    main_slot: Optional[int] = None

    @property
    def burst_window(self) -> bool:
        return (not self.hp_locked) and (self.boss_broken or self.mark_primed)

    @classmethod
    def coerce(cls, state: Union['RotationState', Mapping[str, Any]]) -> 'RotationState':
        if isinstance(state, cls):
            return state
        if not isinstance(state, Mapping):
            raise TypeError(f'state must be RotationState or mapping, got {type(state).__name__}')
        telegraph = str(state.get('telegraph', 'none') or 'none')
        return cls(
            now=float(state.get('now', 0.0)),
            ult_ready=bool(state.get('ult_ready', False)),
            skill_ready=bool(state.get('skill_ready', False)),
            kibo_ready=bool(state.get('kibo_ready', False)),
            hp_locked=bool(state.get('hp_locked', False)),
            telegraph=telegraph,
            boss_broken=bool(state.get('boss_broken', False)),
            mark_primed=bool(state.get('mark_primed', False)),
            low_hp=bool(state.get('low_hp', False)),
            active_slot=state.get('active_slot'),
            main_slot=state.get('main_slot'),
        )


def _check_non_negative_float(value: Any, field_name: str, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RotationValidationError(f'{field_name} must be a number, got {type(value).__name__}')
    out = float(value)
    if out < 0.0 or out > maximum:
        raise RotationValidationError(f'{field_name} must be in [0, {maximum}], got {out}')
    return out


def _normalize_conditions(raw: Any, index: int) -> Tuple[str, ...]:
    if raw is None:
        return ('always',)
    if isinstance(raw, str):
        items: Iterable[Any] = (raw,)
    elif isinstance(raw, (list, tuple)):
        if not raw:
            raise RotationValidationError(f'step[{index}].when cannot be empty')
        items = raw
    else:
        raise RotationValidationError(f'step[{index}].when must be a condition string or list of strings')

    normalized = []
    for cond in items:
        if not isinstance(cond, str):
            raise RotationValidationError(f'step[{index}].when condition must be a string, got {type(cond).__name__}')
        key = cond.strip()
        if key not in VALID_CONDITIONS:
            raise RotationValidationError(
                f'step[{index}].when has unknown condition {key!r}; '
                f'allowed: {sorted(VALID_CONDITIONS)}'
            )
        if key not in normalized:
            normalized.append(key)
    return tuple(normalized)


def _validate_step(raw: Any, index: int) -> RotationStep:
    if not isinstance(raw, Mapping):
        raise RotationValidationError(f'step[{index}] must be a mapping')
    allowed_keys = {'action', 'when', 'duration', 'cooldown', 'target', 'label'}
    extra = set(raw.keys()) - allowed_keys
    if extra:
        raise RotationValidationError(f'step[{index}] has unknown field(s): {sorted(extra)}')

    action = raw.get('action')
    if not isinstance(action, str) or action.strip() not in VALID_ACTIONS:
        raise RotationValidationError(
            f'step[{index}].action must be one of {sorted(VALID_ACTIONS)}, got {action!r}'
        )
    action = action.strip()

    when = _normalize_conditions(raw.get('when'), index)
    duration = _check_non_negative_float(raw.get('duration', 0.0), f'step[{index}].duration', MAX_DURATION_SECONDS)
    cooldown = _check_non_negative_float(raw.get('cooldown', 0.0), f'step[{index}].cooldown', MAX_COOLDOWN_SECONDS)

    target = raw.get('target')
    if action == 'swap':
        if target is None:
            target = 'next'
        elif isinstance(target, bool) or target not in VALID_SWAP_TARGETS:
            raise RotationValidationError(
                f'step[{index}].target for swap must be one of {sorted(VALID_SWAP_TARGETS, key=str)}, got {target!r}'
            )
    elif target is not None:
        raise RotationValidationError(f'step[{index}].target is only valid for swap action')

    label = raw.get('label', '')
    if not isinstance(label, str):
        raise RotationValidationError(f'step[{index}].label must be a string')
    if len(label) > 80:
        raise RotationValidationError(f'step[{index}].label exceeds 80 characters')

    return RotationStep(
        action=action,
        when=when,
        duration=duration,
        cooldown=cooldown,
        target=target,
        label=label.strip(),
    )


def validate_rotation(data: Any) -> RotationProfile:
    """
    Validate raw parsed YAML/JSON mapping and build an immutable ``RotationProfile``.

    Raises:
        RotationValidationError: If any field is missing, unknown, or out of range.
    """
    if not isinstance(data, Mapping):
        raise RotationValidationError('Rotation definition must be a YAML/JSON mapping')

    allowed_root = {'name', 'version', 'description', 'mode', 'character', 'steps'}
    extra = set(data.keys()) - allowed_root
    if extra:
        raise RotationValidationError(f'Unknown top-level field(s): {sorted(extra)}')

    name = data.get('name')
    if not isinstance(name, str) or not name.strip():
        raise RotationValidationError('Rotation name must be a non-empty string')
    name = name.strip()
    if len(name) > 64:
        raise RotationValidationError('Rotation name exceeds 64 characters')

    version = data.get('version', 1)
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise RotationValidationError(f'Unsupported rotation schema version: {version!r} (expected 1)')

    description = data.get('description', '')
    if not isinstance(description, str):
        raise RotationValidationError('description must be a string')

    mode = data.get('mode', 'priority')
    if not isinstance(mode, str) or mode.strip() not in VALID_MODES:
        raise RotationValidationError(f'mode must be one of {sorted(VALID_MODES)}, got {mode!r}')
    mode = mode.strip()

    character = data.get('character', '')
    if isinstance(character, int) and not isinstance(character, bool):
        character = str(character)
    elif not isinstance(character, str):
        raise RotationValidationError('character must be a string or hero id')

    raw_steps = data.get('steps')
    if not isinstance(raw_steps, list) or not raw_steps:
        raise RotationValidationError('steps must be a non-empty list of step definitions')
    if len(raw_steps) > MAX_ROTATION_STEPS:
        raise RotationValidationError(f'steps exceeds maximum of {MAX_ROTATION_STEPS}')

    steps = tuple(_validate_step(step, idx) for idx, step in enumerate(raw_steps))
    return RotationProfile(
        name=name,
        steps=steps,
        version=version,
        description=description.strip(),
        mode=mode,
        character=character.strip(),
    )


def load_rotation_yaml(text_or_path: Union[str, os.PathLike]) -> RotationProfile:
    """
    Safely load and validate a declarative YAML or JSON rotation profile from text or a file path.

    Uses ``yaml.safe_load`` exclusively (never ``yaml.load``, ``eval``, or ``exec``).
    """
    if isinstance(text_or_path, os.PathLike):
        path = os.fspath(text_or_path)
        if not os.path.isfile(path):
            raise RotationValidationError(f'Rotation file not found: {path}')
        with open(path, 'r', encoding='utf-8') as f:
            text = f.read(MAX_ROTATION_BYTES + 1)
    elif isinstance(text_or_path, str):
        if '\n' not in text_or_path and '\r' not in text_or_path and os.path.isfile(text_or_path):
            with open(text_or_path, 'r', encoding='utf-8') as f:
                text = f.read(MAX_ROTATION_BYTES + 1)
        else:
            text = text_or_path
    else:
        raise RotationValidationError(f'Expected YAML text or path, got {type(text_or_path).__name__}')

    if len(text.encode('utf-8')) > MAX_ROTATION_BYTES:
        raise RotationValidationError(f'Rotation payload exceeds {MAX_ROTATION_BYTES} bytes')

    try:
        parsed = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RotationValidationError(f'Invalid or unsafe YAML/JSON rotation: {exc}') from exc

    return validate_rotation(parsed)


def evaluate_condition(condition: str, state: RotationState) -> bool:
    """Pure, table-driven condition check without any dynamic expression evaluation."""
    if condition == 'always':
        return True
    if condition == 'ult_ready':
        return state.ult_ready
    if condition == 'skill_ready':
        return state.skill_ready
    if condition == 'kibo_ready':
        return state.kibo_ready
    if condition == 'not_hp_locked':
        return not state.hp_locked
    if condition == 'hp_locked':
        return state.hp_locked
    if condition == 'telegraph_red':
        return state.telegraph == 'red'
    if condition == 'telegraph_gold':
        return state.telegraph == 'gold'
    if condition == 'burst_window':
        return state.burst_window
    if condition == 'boss_broken':
        return state.boss_broken
    if condition == 'mark_primed':
        return state.mark_primed
    if condition == 'low_hp':
        return state.low_hp
    raise RotationValidationError(f'Unknown condition {condition!r}')


class RotationRunner:
    """
    Stateful executor for a ``RotationProfile``.

    Tracks per-step cooldowns, active step durations (e.g. ``hold_attack`` or ``wait``),
    and sequence cursor while allowing reactive telegraph steps (``telegraph_red`` /
    ``telegraph_gold``) to preempt sustained actions immediately.
    """

    def __init__(self, profile: RotationProfile):
        self.profile = profile
        self._last_fired: Dict[int, float] = {}
        self._cursor: int = 0
        self._active_index: Optional[int] = None
        self._active_until: float = 0.0

    def reset(self) -> None:
        self._last_fired.clear()
        self._cursor = 0
        self._active_index = None
        self._active_until = 0.0

    def _step_ready(self, index: int, step: RotationStep, state: RotationState) -> bool:
        if step.cooldown > 0.0:
            last = self._last_fired.get(index)
            if last is not None and state.now - last < step.cooldown:
                return False
        if step.action == 'swap' and step.target == 'main':
            if state.active_slot is not None and state.main_slot is not None and state.active_slot == state.main_slot:
                return False
        return all(evaluate_condition(cond, state) for cond in step.when)

    def _activate(self, index: int, step: RotationStep, now: float) -> RotationStep:
        self._last_fired[index] = now
        if step.duration > 0.0:
            self._active_index = index
            self._active_until = now + step.duration
        else:
            self._active_index = None
            self._active_until = 0.0
        return step

    def next_action(self, state: Union[RotationState, Mapping[str, Any]]) -> Optional[RotationStep]:
        """
        Choose the next ``RotationStep`` for ``state`` (or ``None`` if no step matches).
        """
        st = RotationState.coerce(state)
        steps = self.profile.steps

        # Reactive telegraph steps (red evade / gold counter) can preempt active hold/wait windows.
        if st.telegraph in ('red', 'gold'):
            for idx, step in enumerate(steps):
                if step.is_reactive and self._step_ready(idx, step, st):
                    return self._activate(idx, step, st.now)

        # Continue an active duration-locked step (e.g., hold_attack / wait) while inside its window.
        if self._active_index is not None:
            if st.now < self._active_until:
                return steps[self._active_index]
            self._active_index = None
            self._active_until = 0.0

        if self.profile.mode == 'sequence':
            total = len(steps)
            for offset in range(total):
                idx = (self._cursor + offset) % total
                step = steps[idx]
                if self._step_ready(idx, step, st):
                    self._cursor = (idx + 1) % total
                    return self._activate(idx, step, st.now)
            return None

        # Default: 'priority' mode — evaluate top-to-bottom each look.
        for idx, step in enumerate(steps):
            if self._step_ready(idx, step, st):
                return self._activate(idx, step, st.now)
        return None


_BUILTIN_SPECS: Dict[str, Dict[str, Any]] = {
    'balanced_burst': {
        'name': 'balanced_burst',
        'version': 1,
        'description': 'Balanced offense with telegraph evade/counter, HP-lock holdback, and break/mark burst priority',
        'mode': 'priority',
        'steps': [
            {'action': 'evade', 'when': 'telegraph_red', 'cooldown': 1.2, 'label': 'limit_evade'},
            {'action': 'counter', 'when': 'telegraph_gold', 'cooldown': 1.5, 'label': 'parry_counter'},
            {'action': 'swap', 'target': 'support', 'when': 'low_hp', 'cooldown': 3.0, 'label': 'low_hp_swap'},
            {'action': 'ultimate', 'when': ['burst_window', 'ult_ready'], 'cooldown': 1.0, 'label': 'burst_ult'},
            {'action': 'skill', 'when': ['burst_window', 'skill_ready'], 'cooldown': 1.5, 'label': 'burst_skill'},
            {'action': 'kibo_skill', 'when': ['burst_window', 'kibo_ready'], 'cooldown': 1.2, 'label': 'burst_kibo'},
            {'action': 'swap', 'target': 'main', 'when': 'burst_window', 'cooldown': 3.0, 'label': 'burst_main'},
            {'action': 'ultimate', 'when': ['ult_ready', 'not_hp_locked'], 'cooldown': 1.0, 'label': 'ult'},
            {'action': 'skill', 'when': ['skill_ready', 'not_hp_locked'], 'cooldown': 1.5, 'label': 'skill'},
            {'action': 'kibo_skill', 'when': ['kibo_ready', 'not_hp_locked'], 'cooldown': 1.2, 'label': 'kibo'},
            {'action': 'attack', 'when': 'always', 'label': 'basic_attack'},
        ],
    },
    'fast_swap_dps': {
        'name': 'fast_swap_dps',
        'version': 1,
        'description': 'High-tempo quick-swap cycle chaining entry skills and bursts across the team',
        'mode': 'priority',
        'steps': [
            {'action': 'evade', 'when': 'telegraph_red', 'cooldown': 1.2, 'label': 'limit_evade'},
            {'action': 'counter', 'when': 'telegraph_gold', 'cooldown': 1.5, 'label': 'parry_counter'},
            {'action': 'ultimate', 'when': ['ult_ready', 'not_hp_locked'], 'cooldown': 1.0, 'label': 'ult'},
            {'action': 'skill', 'when': ['skill_ready', 'not_hp_locked'], 'cooldown': 1.2, 'label': 'skill'},
            {'action': 'kibo_skill', 'when': ['kibo_ready', 'not_hp_locked'], 'cooldown': 1.2, 'label': 'kibo'},
            {'action': 'swap', 'target': 'next', 'when': 'not_hp_locked', 'cooldown': 6.0, 'label': 'quick_swap'},
            {'action': 'attack', 'when': 'always', 'label': 'basic_attack'},
        ],
    },
    'safe_counter': {
        'name': 'safe_counter',
        'version': 1,
        'description': 'Survival-focused rotation prioritizing limit evades, gold counters, and low-HP swaps',
        'mode': 'priority',
        'steps': [
            {'action': 'evade', 'when': 'telegraph_red', 'cooldown': 0.8, 'label': 'fast_evade'},
            {'action': 'counter', 'when': 'telegraph_gold', 'cooldown': 1.0, 'label': 'fast_counter'},
            {'action': 'swap', 'target': 'next', 'when': 'low_hp', 'cooldown': 2.5, 'label': 'defensive_swap'},
            {'action': 'ultimate', 'when': ['ult_ready', 'not_hp_locked'], 'cooldown': 1.0, 'label': 'safe_ult'},
            {'action': 'skill', 'when': ['skill_ready', 'not_hp_locked'], 'cooldown': 1.5, 'label': 'safe_skill'},
            {'action': 'kibo_skill', 'when': ['kibo_ready', 'not_hp_locked'], 'cooldown': 1.5, 'label': 'safe_kibo'},
            {'action': 'attack', 'when': 'always', 'label': 'probe_attack'},
        ],
    },
}

BUILTIN_ROTATIONS: Dict[str, RotationProfile] = {
    key: validate_rotation(spec) for key, spec in _BUILTIN_SPECS.items()
}


def get_builtin_rotation(name: str) -> RotationProfile:
    """Return one of the built-in validated rotation profiles by name."""
    key = (name or '').strip()
    if key not in BUILTIN_ROTATIONS:
        raise RotationValidationError(
            f'Unknown built-in rotation {name!r}; available: {sorted(BUILTIN_ROTATIONS)}'
        )
    return BUILTIN_ROTATIONS[key]
