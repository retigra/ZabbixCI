# PYTHON_ARGCOMPLETE_OK
import argparse
import asyncio
import logging
from collections.abc import Iterable
from sys import argv, exit, version_info

import argcomplete
from zabbix_utils import APINotSupported

from zabbixci._version import __version__
from zabbixci.cache.cache import Cache
from zabbixci.cache.cleanup import Cleanup
from zabbixci.exceptions import BaseZabbixCIError
from zabbixci.logging import CustomFormatter, StatusCodeHandler
from zabbixci.middleware import Middleware, TrapperMiddleware, apply_middleware
from zabbixci.results import RunResult
from zabbixci.settings import ApplicationSettings, ZabbixCISettings
from zabbixci.zabbixci import ZabbixCI

logger = logging.getLogger(__name__)


class CustomArgumentGroup(argparse._ArgumentGroup):
    """
    Customized ArgumentGroup with supporting code to calculate the explicit arguments
    """

    def __init__(self, container, title=None, description=None, **kwargs):
        super().__init__(container, title=None, description=None, **kwargs)
        self._container = container

    def add_argument(self, *args, **kwargs):
        if "explicit" in kwargs:
            self._container.explicit_arguments.extend(args)
            del kwargs["explicit"]

        return super().add_argument(*args, **kwargs)


class CustomArgumentParser(argparse.ArgumentParser):
    """
    Customized ArgumentParser with supporting code to calculate the explicit arguments, and parse them for boolean values when they are set explicitly (key=value)
    """

    explicit_arguments: list[str]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.explicit_arguments = []

    def parse_args(self, args: Iterable[str] | None = None, namespace=None):
        """
        Default parse_args method, but with the ability to set explicit arguments to `true` when they are set without a value
        """
        argument_list: list[str] = []

        argument_list = argv[1:] if args is None else list(args)

        for i, arg in enumerate(argument_list):
            if arg in self.explicit_arguments:
                # Explicit arguments are set to true when provided.
                argument_list.insert(i + 1, "true")
            elif [
                explicit
                for explicit in self.explicit_arguments
                if arg.startswith(f"{explicit}=")
            ]:
                # Only when the user explicitly sets a value (key=value) we parse it as a boolean
                # (no need to add true after the key, the default parser will handle it)
                break

        return super().parse_args(argument_list, namespace)

    def add_argument(self, *args, **kwargs):
        # Add the explicit argument to the list of explicit arguments
        if "explicit" in kwargs:
            self.explicit_arguments.append(kwargs["explicit"])
            del kwargs["explicit"]

        return super().add_argument(*args, **kwargs)

    # Add a custom argument group to the parser, which fills the explicit arguments list
    def add_argument_group(self, *args, **kwargs):
        group = CustomArgumentGroup(self, *args, **kwargs)
        self._action_groups.append(group)
        return group


# Custom function to handle boolean conversion
def str2bool(value):
    if isinstance(value, bool):
        return value
    if value.lower() in ("yes", "true", "t", "1"):
        return True
    elif value.lower() in ("no", "false", "f", "0"):
        return False
    else:
        raise argparse.ArgumentTypeError("Boolean value expected.")


def read_args(args: list[str] | None = None):
    method_parser = CustomArgumentParser(
        description="ZabbixCI is a tool to manage Zabbix templates in a Git repository. ZabbixCI adds version control to Zabbix templates, allowing you to track changes, synchronize templates between different Zabbix servers, and collaborate with other team members.",
        prog="zabbixci",
    )
    method_parser.add_argument(
        "action",
        help="The action to perform",
        choices=[
            "push",
            "pull",
            "clearcache",
            "version",
            "generate-icons",
            "generate-backgrounds",
        ],
    )

    # Provide configuration as file
    method_parser.add_argument(
        "-c",
        "--config",
        help="Provide configuration as YAML file",
    )

    zabbixci_group = method_parser.add_argument_group("ZabbixCI")

    # ZabbixCI
    zabbixci_group.add_argument(
        "--root-template-group",
        help="Zabbix Template Group root, defaults to Templates",
    )
    zabbixci_group.add_argument(
        "--template-prefix-path",
        help="The path in the git repository, used to store the templates",
    )
    zabbixci_group.add_argument(
        "--image-prefix-path",
        help="The path in the git repository, used to store the images",
    )
    zabbixci_group.add_argument(
        "--icon-map-prefix-path",
        help="The path in the git repository, used to store the icon maps",
    )
    zabbixci_group.add_argument(
        "--script-prefix-path",
        help="The path in the git repository, used to store the scripts",
    )
    zabbixci_group.add_argument(
        "--global-macro-prefix-path",
        help="The path in the git repository, used to store the global macros",
    )
    zabbixci_group.add_argument(
        "--template-whitelist",
        help="Comma separated list of templates to include",
    )
    zabbixci_group.add_argument(
        "--template-blacklist",
        help="Comma separated list of templates to exclude",
    )
    zabbixci_group.add_argument(
        "--image-whitelist",
        help="Comma separated list of images to include",
    )
    zabbixci_group.add_argument(
        "--image-blacklist",
        help="Comma separated list of images to exclude",
    )
    zabbixci_group.add_argument(
        "--icon-map-whitelist",
        help="Comma separated list of icon maps to include",
    )
    zabbixci_group.add_argument(
        "--icon-map-blacklist",
        help="Comma separated list of icon maps to exclude",
    )
    zabbixci_group.add_argument(
        "--script-whitelist",
        help="Comma separated list of scripts to include",
    )
    zabbixci_group.add_argument(
        "--script-blacklist",
        help="Comma separated list of scripts to exclude",
    )
    zabbixci_group.add_argument(
        "--global-macro-whitelist",
        help="Comma separated list of global macros to include, set this to synchronize global macros",
    )
    zabbixci_group.add_argument(
        "--global-macro-blacklist",
        help="Comma separated list of global macros to exclude",
    )
    zabbixci_group.add_argument(
        "--script-without-usrgrp",
        help="Comma separated list of scripts to include without user group",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--script-default-usrgrp",
        help="Default user group for scripts",
        default=None,
    )
    zabbixci_group.add_argument(
        "--cache-path",
        help="Cache path for git repository, defaults to ./cache",
    )
    zabbixci_group.add_argument(
        "-n",
        "--dry-run",
        help="Enable or disable dry run.",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--vendor",
        help="Vendor name for templates",
        default=None,
    )
    zabbixci_group.add_argument(
        "--set-version",
        help="Set version on import",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-templates",
        help="Synchronize templates between Zabbix and git",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-icons",
        help="Synchronize icons between Zabbix and git",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-backgrounds",
        help="Synchronize background images between Zabbix and git",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-icon-maps",
        help="Synchronize icon maps between Zabbix and git",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-scripts",
        help="Synchronize scripts between Zabbix and git",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-global-macros",
        help="Synchronize global macros between Zabbix and git",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--sync-secret-global-macros",
        help="Include secret global macros, their values are never exported",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--icon-sizes",
        help="Comma separated list of icon sizes to generate",
    )
    zabbixci_group.add_argument(
        "--background-sizes",
        help="Comma separated list of background sizes to generate",
    )
    zabbixci_group.add_argument(
        "--create-template-groups",
        help="Create template group tree if it does not exist",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--create-rollback-branch",
        help="Create a rollback branch before pulling changes into Zabbix",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--push-rollback-branch",
        help="Push the rollback branches to the remote repository",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_group.add_argument(
        "--linked-template-deletion",
        help="Enable deletion of templates that have linked hosts",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )

    zabbix_group = method_parser.add_argument_group("Zabbix")

    # Zabbix
    zabbix_group.add_argument(
        "--zabbix-url",
        help="Zabbix URL",
    )
    zabbix_group.add_argument(
        "--zabbix-user",
        help="Zabbix user for user/password authentication",
    )
    zabbix_group.add_argument(
        "--zabbix-password",
        help="Zabbix password for user/password authentication",
    )
    zabbix_group.add_argument(
        "--zabbix-token",
        help="Zabbix token for token authentication (preferred)",
    )

    git_group = method_parser.add_argument_group("Git")

    # Git
    git_group.add_argument(
        "--remote",
        help="URL of the remote git repository, supports ssh and http(s)",
    )
    git_group.add_argument(
        "--pull-branch",
        help="Branch to pull from",
    )
    git_group.add_argument(
        "--push-branch",
        help="Branch to push to",
    )
    git_group.add_argument(
        "--git-username",
        help="Git username, used for http(s) authentication",
    )
    git_group.add_argument(
        "--git-password",
        help="Git password, used for http(s) authentication",
    )
    git_group.add_argument(
        "--git-pubkey",
        help="SSH public key, used for ssh authentication",
    )
    git_group.add_argument(
        "--git-privkey",
        help="SSH private key, used for ssh authentication",
    )
    git_group.add_argument(
        "--git-keypassphrase",
        help="SSH key passphrase, used for ssh authentication",
    )
    git_group.add_argument(
        "--git-author-name",
        help="Git author name",
    )
    git_group.add_argument(
        "--git-author-email",
        help="Git author email",
    )
    git_group.add_argument(
        "-m",
        "--git-commit-message",
        help="Git commit message",
    )

    # Reporting
    trapper_group = method_parser.add_argument_group("Zabbix trapper")
    trapper_group.add_argument(
        "--trapper",
        help="Report the outcome and logs of push and pull to Zabbix trapper items, requires Zabbix 7.0+",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    trapper_group.add_argument(
        "--trapper-host",
        help="Technical name of the Zabbix host linked to the ZabbixCI template, defaults to ZabbixCI",
    )
    trapper_group.add_argument(
        "--trapper-log-level",
        help="Minimum level of the logs to report (DEBUG, INFO, WARNING or ERROR), defaults to WARNING",
    )
    trapper_group.add_argument(
        "--trapper-zabbix-url",
        help="URL of the Zabbix server to report to, defaults to the synchronized Zabbix server",
    )
    trapper_group.add_argument(
        "--trapper-zabbix-user",
        help="Zabbix user for reporting",
    )
    trapper_group.add_argument(
        "--trapper-zabbix-password",
        help="Zabbix password for reporting",
    )
    trapper_group.add_argument(
        "--trapper-zabbix-token",
        help="Zabbix API token for reporting",
    )

    zabbixci_advanced_group = method_parser.add_argument_group("ZabbixCI advanced")

    # ZabbixCI advanced
    zabbixci_advanced_group.add_argument(
        "-v",
        "--verbose",
        help="Enable verbose logging",
        dest="verbose",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "-vv",
        "--debug",
        help="Enable debug logging",
        dest="debug",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "-vvv",
        "--debug-all",
        help="Enable debug logging for all modules",
        dest="debug_all",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "--batch-size",
        help="Batch size for Zabbix API export requests",
        type=int,
    )
    zabbixci_advanced_group.add_argument(
        "--ignore-template-version",
        help="Ignore template versions on import, useful for initial import",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "--out-of-scope-linked-template-deletion",
        help="Enable deletion of templates that are linked to templates outside the ZabbixCI scope",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "--skip-version-check",
        help="Skip version check for Zabbix API",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "--insecure-ssl-verify",
        help="Disable SSL verification for Zabbix API and git, only use for testing",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )
    zabbixci_advanced_group.add_argument(
        "--ca-bundle",
        help="Path to CA bundle for SSL verification",
    )
    zabbixci_advanced_group.add_argument(
        "--regex-matching",
        help="Use regex matching for template and image whitelists and blacklists",
        const=True,
        default=None,
        type=str2bool,
        nargs="?",
        explicit=True,
    )

    argcomplete.autocomplete(method_parser)

    return method_parser.parse_args(args)


def parse_cli(custom_args: list[str] | None = None):
    """
    Run ZabbixCI reading the command line arguments

    param custom_args: Custom arguments to parse instead of reading from the command line
    """
    settings = ZabbixCISettings()
    settings.from_env()

    args = read_args(custom_args)
    arguments = vars(args)

    if args.config:
        settings.read_config(args.config)

    for key, value in arguments.items():
        if value is not None:
            setattr(settings, key.upper(), value)

    global_level = (
        logging.DEBUG
        if settings.DEBUG_ALL
        else logging.INFO
        if settings.VERBOSE
        else logging.WARN
    )

    ch = logging.StreamHandler()

    ch.setFormatter(CustomFormatter())

    logging.basicConfig(
        level=global_level,
        handlers=[ch],
    )

    zabbixci_level = (
        logging.DEBUG
        if settings.DEBUG or settings.DEBUG_ALL
        else logging.INFO
        if settings.VERBOSE
        else logging.WARN
    )

    zabbixci_logger = logging.getLogger("zabbixci")
    zabbixci_logger.setLevel(zabbixci_level)

    # Middleware can lower the level of the logger, keep that out of the console
    ch.setLevel(zabbixci_level)

    settings_debug = {
        **settings.__dict__,
        "ZABBIX_PASSWORD": "********",
        "ZABBIX_TOKEN": "********",
        "REMOTE": "********",
        "GIT_PASSWORD": "********",
        "GIT_KEYPASSPHRASE": "********",
        "TRAPPER_ZABBIX_PASSWORD": "********",
        "TRAPPER_ZABBIX_TOKEN": "********",
    }

    logger.debug("Settings: %s", settings_debug)

    Cache(settings.CACHE_PATH)

    if args.action == "clearcache":
        Cleanup.cleanup_cache(settings, full=True)
    else:
        zabbixci = ZabbixCI(settings)
        asyncio.run(run_zabbixci(zabbixci, args.action))


def create_middlewares(settings: ApplicationSettings) -> list[Middleware]:
    """
    Create the middlewares that are enabled in the settings
    """
    middlewares: list[Middleware] = []

    if settings.TRAPPER:
        middlewares.append(TrapperMiddleware(settings))

    return middlewares


async def synchronize(zabbixci: ZabbixCI, action: str) -> RunResult:
    """
    Run push or pull, including the setup of the connections
    """
    zabbixci.create_git()
    await zabbixci.create_zabbix()

    return await (zabbixci.push() if action == "push" else zabbixci.pull())


async def run_zabbixci(zabbixci: ZabbixCI, action: str):
    status_handler = StatusCodeHandler()
    logging.getLogger().addHandler(status_handler)

    exit_code = 0

    async def run() -> RunResult:
        try:
            return await synchronize(zabbixci, action)
        finally:
            # Errors in middleware do not affect the status of the run
            logging.getLogger().removeHandler(status_handler)

    try:
        if action == "version":
            zapi_version = "Unknown"
            try:
                await zabbixci.create_zabbix()
            except APINotSupported as e:
                print(f"Zabbix API version not supported by zabbix_utils: {e}")  # noqa: T201
            except Exception:  # noqa: S110
                pass

            if hasattr(zabbixci, "_zabbix"):
                zapi_version = str(zabbixci._zabbix.zapi.version)

            print(f"ZabbixCI version {__version__}")  # noqa: T201
            print(f"ZabbixAPI version {zapi_version}")  # noqa: T201
            print(  # noqa: T201
                f"Python version {version_info.major}.{version_info.minor}.{version_info.micro}"
            )

        elif action in ("push", "pull"):
            await apply_middleware(action, run, create_middlewares(zabbixci.settings))

        elif action == "generate-icons":
            zabbixci.create_git()
            zabbixci.generate_images("icon")

        elif action == "generate-backgrounds":
            zabbixci.create_git()
            zabbixci.generate_images("background")

    except KeyboardInterrupt:
        logger.error("Interrupted by user")
        exit_code = 130
    except SystemExit as e:
        logger.debug("Script exited with code %s", e.code)
        exit_code = int(e.code or 1)
    except BaseZabbixCIError as e:
        logger.error(e)
        exit_code = 1
    except Exception:
        logger.exception("Unexpected error:")
        exit_code = 129
    finally:
        # Not set for actions without Zabbix, or when an earlier step failed
        if hasattr(zabbixci, "_zabbix"):
            await zabbixci._zabbix.zapi.logout()
            await zabbixci._zabbix.zapi.client_session.close()

        # No exception was raised, return status code from logger
        if exit_code == 0:
            exit_code = status_handler.status_code

        if exit_code != 0:
            logger.error("ZabbixCI run completed with errors")
        exit(exit_code)


if __name__ == "__main__":
    parse_cli()
