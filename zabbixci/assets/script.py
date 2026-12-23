from hashlib import sha256
from typing import TextIO, TypedDict

from ruamel.yaml import YAML

from zabbixci.assets.asset import Asset
from zabbixci.cache.cache import Cache
from zabbixci.settings import ApplicationSettings

yaml = YAML()


def script_filename(name: str) -> str:
    """
    Create a unique, filesystem-safe filename for a script name.

    A "/" can't be used in a filename and subdirectories are reserved for the menu
    path, so it is replaced by "_". A hash of the name is added to keep the filename
    unique. For example a/b becomes a_b-<hash>.yaml. Other names are used as is.
    """
    if "/" not in name:
        return f"{name}.yaml"

    digest = sha256(name.encode()).hexdigest()[:12]
    return f"{name.replace('/', '_')}-{digest}.yaml"


class ScriptParameter(TypedDict):
    name: str
    value: str


class Script(Asset):
    """
    Python representation of a Zabbix script https://www.zabbix.com/documentation/7.0/en/manual/api/reference/script/object#script.
    """

    scriptid: str
    name: str
    command: str
    host_access: str
    usrgrpid: str
    groupid: str
    description: str
    confirmation: str
    type: str
    execute_on: str
    timeout: str
    scope: str
    port: str
    authtype: str
    username: str
    password: str
    publickey: str
    privatekey: str
    menu_path: str
    url: str
    new_window: str
    manualinput: str
    manualinput_prompt: str
    manualinput_validator: str
    manualinput_validator_type: str
    manualinput_default_value: str
    parameters: list[ScriptParameter]
    settings: ApplicationSettings

    def __init__(self, settings: ApplicationSettings, **kwargs):
        self.settings = settings

        for key, value in kwargs.items():
            setattr(self, key, value)

        self.parameters = [
            {"name": param.get("name", ""), "value": param.get("value", "")}
            for param in kwargs.get("parameters", [])
        ]

    @property
    def unique_name(self) -> str:
        if self.menu_path:
            return f"{self.menu_path}/{self.name}"
        return self.name

    @property
    def key(self) -> tuple[str, str]:
        """
        Identity of the script in Zabbix. Unlike unique_name, this separates the script
        "a/b" from the script "b" in the menu "a".
        """
        return (self.menu_path, self.name)

    @property
    def filename(self) -> str:
        return script_filename(self.name)

    @property
    def zabbix_dict(self) -> dict:
        return {
            "name": self.name,
            "command": self.command,
            "host_access": self.host_access,
            "usrgrpid": self.usrgrpid,
            "groupid": self.groupid,
            "description": self.description,
            "confirmation": self.confirmation,
            "type": self.type,
            "execute_on": self.execute_on,
            "timeout": self.timeout,
            "scope": self.scope,
            "port": self.port,
            "authtype": self.authtype,
            "username": self.username,
            "password": self.password,
            "publickey": self.publickey,
            "privatekey": self.privatekey,
            "menu_path": self.menu_path,
            "url": self.url,
            "new_window": self.new_window,
            "manualinput": self.manualinput,
            "manualinput_prompt": self.manualinput_prompt,
            "manualinput_validator": self.manualinput_validator,
            "manualinput_validator_type": self.manualinput_validator_type,
            "manualinput_default_value": self.manualinput_default_value,
            "parameters": self.parameters,
        }

    @classmethod
    def from_zabbix(cls, script: dict, settings: ApplicationSettings):
        """
        Construct Script object from Zabbix API response.
        """
        return cls(
            settings=settings,
            **script,
        )

    def _yaml_dump(self, stream: TextIO):
        """
        Dump Zabbix importable template to stream
        """
        script_export = self.__dict__.copy()

        del script_export["scriptid"]  # scriptid is not part of the export
        del script_export["settings"]  # settings is not part of the export

        yaml.dump(script_export, stream)

    def save(self):
        # The menu path is the folder structure to the file
        folder = f"{self.settings.CACHE_PATH}/{self.settings.SCRIPT_PREFIX_PATH}/{self.menu_path}"

        Cache.makedirs(folder)

        with Cache.open(
            f"{folder}/{self.filename}",
            "w",
        ) as file:
            self._yaml_dump(file)

    @staticmethod
    def open(path: str, settings: ApplicationSettings):
        """
        Open a template from the cache
        """
        with Cache.open(path, "r") as file:
            return Script(**yaml.load(file), settings=settings)
