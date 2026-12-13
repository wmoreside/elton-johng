import logging
import sys

from discord.utils import setup_logging
from dotenv import load_dotenv

from elton_johng.bot import EltonJohng
from elton_johng.config import Config, ConfigError
from elton_johng.dependencies import MissingDependenciesError, check_dependencies

_logger = logging.getLogger(__name__)


def main() -> None:
    setup_logging()

    try:
        load_dotenv()
        config = Config.from_env()
    except ConfigError as exc:
        _logger.error("Failed to load config: %s", exc)
        sys.exit(1)

    try:
        check_dependencies()
    except MissingDependenciesError as exc:
        _logger.error("Failed dependency check: %s", exc)
        sys.exit(1)

    bot = EltonJohng(config.guild)
    bot.run(config.bot_token, log_handler=None)
