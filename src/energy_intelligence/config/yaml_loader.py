
from pathlib import Path

import yaml

from energy_intelligence.common.exceptions import ConfigurationError


# Locate the project root directory.
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Locate the root-level configuration directory.
CONFIG_DIR = PROJECT_ROOT / "config"


def load_yaml(filename: str) -> dict:
    """
    Load a YAML configuration file and return its contents as a dictionary.

    Raises ConfigurationError if the file is missing, invalid,
    or does not contain a YAML dictionary.
    """
    file_path = CONFIG_DIR / filename

    try:
        with file_path.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file)

    except FileNotFoundError as exc:
        raise ConfigurationError(
            f"Configuration file not found: {file_path}"
        ) from exc

    except yaml.YAMLError as exc:
        raise ConfigurationError(
            f"Invalid YAML configuration: {file_path}"
        ) from exc

    if not isinstance(data, dict):
        raise ConfigurationError(
            f"Configuration must contain a YAML dictionary: {file_path}"
        )

    return data
