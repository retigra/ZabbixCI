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

    def minify(self):
        return GlobalMacro(
            name=self.name,
            value=None,
            description="",
            type=self.type,
            global_macro_id=self.global_macro_id,
        )

    @property
    def export_dict(self):
        data: dict = {"name": self.name}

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
        name = macro.get("macro")

        if not name:
            raise ValueError("Macro name is missing in Zabbix macro object")

        macro_type = macro.get("type", 0)
        if isinstance(macro_type, str) and macro_type.isdigit():
            macro_type = int(macro_type)

        value = None if macro_type == SECRET_TYPE else macro.get("value", "")

        return cls(
            name=name,
            value=value,
            description=macro.get("description", "") or "",
            type=int(macro_type),
            global_macro_id=int(macro["globalmacroid"])
            if macro.get("globalmacroid")
            else None,
        )

    @classmethod
    def open(cls, path: str):
        with Cache.open(path, "r") as file:
            data = yaml.load(file) or {}

        return cls(
            name=data["name"],
            value=data.get("value"),
            description=data.get("description", "") or "",
            type=int(data["type"]),
        )

    @classmethod
    def partial_open(cls, path: str):
        """
        Load only the identifying fields of a macro from disk.
        """
        macro = cls.open(path)
        if not macro:
            return None
        return macro.minify()
