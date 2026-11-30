"""Regenerate this mod's config and decorated task entries, without staging files."""
import copy
import re

from alasio.codegen.python import CodeGen
from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.config_dev.parse.base import read_yaml_mapping
from alasio.config_dev.parse.parse_task_entry import TaskEntryInfo
from alasio.ext.env import set_project_root
from alasio.ext.file.jsonfile import write_json_custom_indent
from alasio.ext.file.yamlfile import write_yaml
from alasio.ext.path.calc import to_python_import


def native_auto_groups(registry):
    """One opt-in budget per captured stage; choices are never inferred."""
    groups = {}
    for spec in registry.values():
        group = spec['config_group']
        if not re.fullmatch(r'NativeAuto[A-Za-z0-9]+', group) or group in groups:
            raise ValueError(f'Invalid or duplicate native-auto config group: {group}')
        groups[group] = {'args': {
            'Enabled': False,
            'Schedule': {'value': spec['default_schedule'], 'option': spec['schedule_choices']},
            'Priority': {'value': 100, 'range': '0~1000'},
            'Difficulty': {'value': spec['difficulty'], 'option': spec['supported_difficulties']},
            'MaxRuns': {'value': 1, 'range': '0~100'},
            'ResourceCap': {'value': spec['cost'], 'range': '0~100000'},
            'Reserve': {'value': 0, 'range': '0~100000'},
            'Multiplier': {'value': 1, 'option': spec['supported_multipliers']},
        }}
    return groups


def native_auto_documents(args, tasks, registry):
    args, tasks = copy.deepcopy(args), copy.deepcopy(tasks)
    # NativeAuto is reserved for registry-generated groups, including stale ones.
    args = {key: value for key, value in args.items() if not key.startswith('NativeAuto')}
    groups = native_auto_groups(registry)
    args.update(groups)
    for task in ('DailyRoutine', 'WeeklyRoutine'):
        entry = tasks[task]
        entry['groups'] = {key: value for key, value in entry['groups'].items()
                           if not key.startswith('NativeAuto')}
        entry['displays'] = [card for card in entry['displays']
                             if not any((ref if isinstance(ref, str) else ref.get('group', ''))
                                        .startswith('NativeAuto') for ref in card)]
        for group in groups:
            entry['groups'][group] = None if task == 'DailyRoutine' else {'task': 'DailyRoutine'}
            entry['displays'].append([group] if task == 'DailyRoutine'
                                     else [{'task': 'DailyRoutine', 'group': group}])
    return args, tasks


class Generator(IndexGenerator):
    def _generate(self, gitadd=None):
        from module.combat import stage_registry
        registry = stage_registry()
        routine = self.path_config.joinpath('routine')
        args_file = routine.joinpath('routine.args.yaml')
        tasks_file = routine.joinpath('routine.tasks.yaml')
        args, tasks = read_yaml_mapping(args_file), read_yaml_mapping(tasks_file)
        generated_args, generated_tasks = native_auto_documents(args, tasks, registry)
        if generated_args != args:
            write_yaml(args_file, generated_args, skip_same=True)
        if generated_tasks != tasks:
            write_yaml(tasks_file, generated_tasks, skip_same=True)
        super()._generate(gitadd=gitadd)
        write_json_custom_indent(routine.joinpath('native_auto_stages.json'), registry, skip_same=True)

    def generate_task_entry_file(self, gitadd=None):
        # Upstream discards task results. Preserve them for direct CLI dispatch.
        entries = self.task_entry_data
        if 'MapRoundTrip' not in entries:
            raise ValueError("Missing decorated MapRoundTrip task in module/")
        # Both routine names must come from the real decorated entrypoint.
        for name in ('DailyRoutine', 'WeeklyRoutine'):
            expected = TaskEntryInfo(task=name, cls='Routine', func='run', file='module/routine.py')
            if entries.get(name) != expected:
                raise ValueError(f'{name} must decorate module.routine.Routine.run')
        gen = CodeGen()
        gen.FromImport('alasio.base.scheduler.scheduler').Import('AlasioScheduler')
        gen.CommentCodeGen('module.config.gen')
        with gen.Class('TaskEntryGenerated').set_inherit('AlasioScheduler'):
            for name, item in sorted(entries.items()):
                with gen.Def(name).set_args('self'):
                    gen.FromImport(to_python_import(item.file)).Import(item.cls)
                    gen.Raw(f'return {item.cls}(config=self.config, device=self.device).{item.func}()')
        gen.write(self.task_entry_file, skip_same=True)


def main():
    set_project_root(__file__, up=3)
    entry = ModEntry.create(__file__, uppath=3)
    # generate() also stages changes and writes a deployment template outside the mod config.
    Generator(entry)._generate()


if __name__ == '__main__':
    main()
