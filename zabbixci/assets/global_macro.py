import logging
from hashlib import sha256
from typing import TextIO

from ruamel.yaml import YAML

from zabbixci.assets.asset import Asset
from zabbixci.cache.cache import Cache
from zabbixci.settings import ApplicationSettings

logger = logging.getLogger(__name__)
yaml = YAML()

# Macro type of secret text macros, Zabbix never returns their value
SECRET_TYPE = 1


def macro_filename(name: str) -> str:
    """
    Create a unique, filesystem-safe filename for a macro name.

    Macro names only contain A-Z, 0-9, "_" and ".", so they are used as is. The
    context ({$MACRO:context}) can hold any character, so it is always replaced
    by a hash. The hash is separated by "-", which can't occur in a macro name.
    For example {$FOO} becomes FOO.yaml and {$FOO:"bar"} becomes FOO-<hash>.yaml.
    """
    inner = name.removeprefix("{$").removesuffix("}")
    macro, separator, context = inner.partition(":")

    if not separator:
        return f"{macro}.yaml"

    digest = sha256(context.encode()).hexdigest()[:12]
    return f"{macro}-{digest}.yaml"


class GlobalMacro(Asset):
    global_macro_id: int | None = None
    name: str
    value: str | None
    description: str
    type: int
    settings: ApplicationSettings

    def __init__(
        self,
        *,
        settings: ApplicationSettings,
        name: str,
        value: str | None,
        description: str = "",
        type: int = 0,
        global_macro_id: int | None = None,
    ):
        self.name = name
        self.value = value
        self.description = description
        self.type = int(type)
        self.global_macro_id = global_macro_id
        self.settings = settings

    def __str__(self):
        return self.name

    def _yaml_dump(self, stream: TextIO):
        yaml.dump(self.export_dict, stream)

    @property
    def filename(self) -> str:
        return macro_filename(self.name)

    @property
    def is_secret(self) -> bool:
        return self.type == SECRET_TYPE

    def save(self):
        cache_path = (
            f"{self.settings.CACHE_PATH}/{self.settings.GLOBAL_MACRO_PREFIX_PATH}"
        )

        Cache.makedirs(cache_path)

        with Cache.open(
            f"{cache_path}/{self.filename}",
            "w",
        ) as file:
            self._yaml_dump(file)

    @property
    def export_dict(self):
        data: dict = {"macro": self.name}

        # Secret values can't be read from Zabbix, so they are left out of the
        # export. A value can still be added in Git to set it on import.
        if self.value is not None:
            data["value"] = self.value

        data["description"] = self.description
        data["type"] = int(self.type)

        return data

    @classmethod
    def from_zabbix(cls, macro: dict, settings: ApplicationSettings):
        """
        Create a GlobalMacro object from a Zabbix API macro object.
        """
        macro_type = int(macro["type"])

        return cls(
            settings=settings,
            name=macro["macro"],
            # Zabbix never returns the value of a secret macro
            value=None if macro_type == SECRET_TYPE else macro["value"],
            description=macro["description"],
            type=macro_type,
            global_macro_id=int(macro["globalmacroid"]),
        )

    @classmethod
    def open(cls, path: str, settings: ApplicationSettings):
        with Cache.open(path, "r") as file:
            data = yaml.load(file)

        return cls(
            settings=settings,
            name=data["macro"],
            # Secret macros are exported without a value
            value=data.get("value"),
            description=data["description"],
            type=int(data["type"]),
        )
