from ._index.config_generated import ConfigGenerated


class Config(ConfigGenerated):
    """Azur Promilia's persistent Alasio config."""

    runner_owns_delay = False

    def task_delay(self, *args, **kwargs):
        # Only the scheduler may advance a routine after validating its result.
        if not self.runner_owns_delay:
            return super().task_delay(*args, **kwargs)
