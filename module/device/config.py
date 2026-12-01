from alasio.device.config import DeviceConfig as AlasioDeviceConfig


class DeviceConfig(AlasioDeviceConfig):
    """
    The values the device reads from the user config, `Group_Arg` is bound to `config.Group.Arg`
    """

    def __init__(self):
        super().__init__()
        # Group `Game`, set without broadcasting, there is no config bound yet
        object.__setattr__(self, 'Game_PackageName', 'auto')
