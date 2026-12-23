import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class Freebies(a.GroupBase):
    Mail: bool = True
    Pami: bool = True
    SignIn: bool = True
    Journey: bool = True
    Event: bool = True
    Codex: bool = True
    Achievement: bool = True
    Shop: bool = True


class BattlePass(a.GroupBase):
    SoulChoice: bool = False
    SoulBox: bool = False


class Redeem(a.GroupBase):
    PublicCodes: bool = True
    Codes: str = ''
    Record: str = ''
    RecordChecked: bool = False
