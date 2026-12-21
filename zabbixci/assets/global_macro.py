import logging
import re
from typing import TextIO

from ruamel.yaml import YAML

from zabbixci.assets.asset import Asset
from zabbixci.cache.cache import Cache
from zabbixci.settings import ApplicationSettings

logger = logging.getLogger(__name__)
yaml = YAML()

# Macro type of secret text macros, Zabbix never returns their value
SECRET_TYPE = 1


def slugify(name: str) -> str:
    """
    Create a stable, filesystem-safe filename for a macro name.
    """
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
    return f"{clean}.yaml"


class GlobalMacro(Asset):
    global_macro_id: int | None = None
    name: str
    value: str | None
    description: str
    type: int

    def __init__(
        self,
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

    def __str__(self):
        return self.name

    def _yaml_dump(self, stream: TextIO):
        yaml.dump(self.export_dict, stream)

    @property
    def filename(self) -> str:
        return slugify(self.name)

    @property
    def is_secret(self) -> bool:
        return self.type == SECRET_TYPE

    def save(self, settings: ApplicationSettings):
        cache_path = f"{settings.CACHE_PATH}/{settings.GLOBAL_MACRO_PREFIX_PATH}/"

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
    def from_zabbix(cls, macro: dict):
        """
        Create a GlobalMacro object from a Zabbix API macro object.
        """
        macro_type = int(macro["type"])

        return cls(
            name=macro["macro"],
            # Zabbix never returns the value of a secret macro
            value=None if macro_type == SECRET_TYPE else macro["value"],
            description=macro["description"],
            type=macro_type,
            global_macro_id=int(macro["globalmacroid"]),
        )

    @classmethod
    def open(cls, path: str):
        with Cache.open(path, "r") as file:
            data = yaml.load(file)

        return cls(
            name=data["macro"],
            # Secret macros are exported without a value
            value=data.get("value"),
            description=data["description"],
            type=int(data["type"]),
        )
