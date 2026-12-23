import json
import logging
import socket
import time
from collections import deque
from collections.abc import Generator
from contextlib import contextmanager
from copy import copy

from regex import sub

from zabbixci._version import __version__
from zabbixci.exceptions import ConfigurationError
from zabbixci.middleware.middleware import NextCall
from zabbixci.results import RunResult
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbix import ZabbixConstants
from zabbixci.zabbixci import ZabbixCI

logger = logging.getLogger(__name__)

# Item keys in the ZabbixCI template
RUN_KEY = "zabbixci.run[{action}]"
LOG_KEY = "zabbixci.log"

STATUS_SUCCESS = 0
STATUS_ERRORS = 1
STATUS_FAILED = 2

# Everything is sent in a single request, stay well below the 16 MB limit of the frontend
MAX_LOG_RECORDS = 500
MAX_VALUE_LENGTH = 8000
TIMEOUT = 30

# Shorter values are likely to be part of regular words
MIN_SECRET_LENGTH = 8

SECRET_SETTINGS = [
    "ZABBIX_PASSWORD",
    "ZABBIX_TOKEN",
    "GIT_PASSWORD",
    "GIT_KEYPASSPHRASE",
    "TRAPPER_ZABBIX_PASSWORD",
    "TRAPPER_ZABBIX_TOKEN",
]


class TrapperLogHandler(logging.Handler):
    """
    Collect logs as values for a Zabbix log item, and count the warnings and errors

    :param action: Action that is being logged
    :param log_level: Minimum level of the collected logs, does not affect the counts
    :param secrets: Values to remove from the logs
    """

    def __init__(self, action: str, log_level: int, secrets: list[str]):
        super().__init__(min(log_level, logging.WARNING))
        self.action = action
        self.log_level = log_level
        self.secrets = secrets
        self.warnings = 0
        self.errors = 0
        self.dropped = 0
        self.values: deque[dict] = deque(maxlen=MAX_LOG_RECORDS)
        self._last_time = 0
        self.setFormatter(
            logging.Formatter("[%(levelname)s] [%(action)s] %(name)s: %(message)s")
        )

    def redact(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, "********")

        # Credentials in URLs, like https://user:token@example.com
        text = sub(r"://[^/@\s]+@", "://********@", text)

        # Terminal colors
        return sub(r"\x1b\[[0-9;]*m", "", text)

    def emit(self, record: logging.LogRecord):
        if record.levelno >= logging.ERROR:
            self.errors += 1
        elif record.levelno >= logging.WARNING:
            self.warnings += 1

        if record.levelno < self.log_level:
            return

        try:
            record = copy(record)
            record.action = self.action
            message = self.redact(self.format(record))[:MAX_VALUE_LENGTH]
        except Exception:
            self.handleError(record)
            return

        # Zabbix rejects multiple values of an item with the same timestamp
        self._last_time = max(int(record.created * 1e9), self._last_time + 1)

        if len(self.values) == MAX_LOG_RECORDS:
            self.dropped += 1

        self.values.append(
            {
                "value": message,
                "clock": self._last_time // 10**9,
                "ns": self._last_time % 10**9,
            }
        )


class TrapperMiddleware:
    """
    Send the outcome and logs of a run to Zabbix trapper items using `history.push`.

    Problems while sending are logged as a warning, they never affect the run.

    :param settings: Settings of the run
    """

    def __init__(self, settings: ApplicationSettings):
        self.settings = settings

        level = logging.getLevelNamesMapping().get(
            str(settings.TRAPPER_LOG_LEVEL).upper()
        )

        if not level:
            raise ConfigurationError(
                f"Invalid TRAPPER_LOG_LEVEL: {settings.TRAPPER_LOG_LEVEL}"
            )

        self.log_level = level
        self.connection_settings = self._connection_settings()

    def _connection_settings(self) -> ApplicationSettings:
        """
        Settings to connect to the Zabbix server that receives the values
        """
        settings = copy(self.settings)

        has_credentials = bool(
            settings.TRAPPER_ZABBIX_TOKEN
            or (settings.TRAPPER_ZABBIX_USER and settings.TRAPPER_ZABBIX_PASSWORD)
        )

        if settings.TRAPPER_ZABBIX_URL:
            # Never send the credentials of one Zabbix server to another
            if not has_credentials:
                raise ConfigurationError(
                    "TRAPPER_ZABBIX_URL requires TRAPPER_ZABBIX_TOKEN, "
                    "or TRAPPER_ZABBIX_USER and TRAPPER_ZABBIX_PASSWORD"
                )

            settings.ZABBIX_URL = settings.TRAPPER_ZABBIX_URL
            settings.ZABBIX_KWARGS = {}

        if has_credentials:
            settings.ZABBIX_TOKEN = settings.TRAPPER_ZABBIX_TOKEN
            settings.ZABBIX_USER = settings.TRAPPER_ZABBIX_USER
            settings.ZABBIX_PASSWORD = settings.TRAPPER_ZABBIX_PASSWORD

        return settings

    async def __call__(self, action: str, call_next: NextCall) -> RunResult:
        if self.settings.DRY_RUN:
            logger.debug("Dry run enabled, not reporting to Zabbix")
            return await call_next()

        secrets = [
            str(value)
            for key in SECRET_SETTINGS
            if (value := getattr(self.settings, key, None))
            and len(str(value)) >= MIN_SECRET_LENGTH
        ]
        handler = TrapperLogHandler(action, self.log_level, secrets)
        result: RunResult | None = None
        error: BaseException | None = None
        start = time.monotonic()

        try:
            with self._capture_logs(handler):
                result = await call_next()
            return result
        except BaseException as e:
            error = e
            raise
        finally:
            duration = time.monotonic() - start
            await self._report(action, handler, duration, result, error)

    @staticmethod
    @contextmanager
    def _capture_logs(handler: TrapperLogHandler) -> Generator[None]:
        """
        Attach the handler to the ZabbixCI logs. The logger may be set to a higher level
        than the handler, lower it for the duration of the run.
        """
        source = logging.getLogger("zabbixci")
        level = source.level

        if source.getEffectiveLevel() > handler.level:
            source.setLevel(handler.level)

        source.addHandler(handler)

        try:
            yield
        finally:
            source.removeHandler(handler)
            source.setLevel(level)

    async def _report(
        self,
        action: str,
        handler: TrapperLogHandler,
        duration: float,
        result: RunResult | None,
        error: BaseException | None,
    ):
        description = ""
        status = STATUS_ERRORS if handler.errors else STATUS_SUCCESS

        if error is not None:
            status = STATUS_FAILED
            description = handler.redact(f"{type(error).__name__}: {error}")
            handler.handle(
                logger.makeRecord(
                    logger.name,
                    logging.ERROR,
                    "",
                    0,
                    "Run failed: %s",
                    (description,),
                    None,
                )
            )

        run = {
            "version": __version__,
            "status": status,
            "error": description[:MAX_VALUE_LENGTH],
            "duration": round(duration, 3),
            "warnings": handler.warnings,
            "errors": handler.errors,
            "logs_dropped": handler.dropped,
        }

        if result is not None:
            run |= {"changed": int(result.changed), **result.stats()}

        values = [
            {"key": RUN_KEY.format(action=action), "value": json.dumps(run)},
            *({"key": LOG_KEY, **value} for value in handler.values),
        ]

        try:
            await self._send(
                [{"host": self.settings.TRAPPER_HOST, **value} for value in values]
            )
        except (Exception, SystemExit) as e:
            logger.warning(
                "Could not report to Zabbix: %s", handler.redact(str(e) or repr(e))
            )

    async def _send(self, values: list[dict]):
        """
        Send values over a separate connection, the connection of the run might be missing
        or closed when the run failed.
        """
        zabbixci = ZabbixCI(self.connection_settings, logger=logger)

        # zabbix_utils does not apply its timeout to synchronous requests
        default_timeout = socket.getdefaulttimeout()
        socket.setdefaulttimeout(TIMEOUT)

        try:
            await zabbixci.create_zabbix()
            zabbix = zabbixci._zabbix

            if zabbix.api_version < ZabbixConstants.HISTORY_PUSH_SUPPORTED_VERSION:
                logger.warning(
                    "Reporting to Zabbix requires version %s or later, found %s",
                    ZabbixConstants.HISTORY_PUSH_SUPPORTED_VERSION,
                    zabbix.api_version,
                )
                return

            response = zabbix.push_history(values)
        finally:
            try:
                if hasattr(zabbixci, "_zabbix"):
                    await zabbixci._zabbix.zapi.logout()
                    await zabbixci._zabbix.zapi.client_session.close()
            finally:
                socket.setdefaulttimeout(default_timeout)

        errors = [item["error"] for item in response["data"] if "error" in item]

        if errors:
            logger.warning(
                "Zabbix rejected %d of %d values for host %s: %s",
                len(errors),
                len(values),
                self.settings.TRAPPER_HOST,
                ", ".join(sorted(set(errors))),
            )
        else:
            logger.info(
                "Reported to Zabbix host %s: %d values",
                self.settings.TRAPPER_HOST,
                len(values),
            )
