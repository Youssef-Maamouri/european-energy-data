
import pytest

import energy_intelligence.config.yaml_loader as yaml_loader

from energy_intelligence.common.exceptions import ConfigurationError


def test_load_valid_yaml(tmp_path, monkeypatch):
    """Test that a valid YAML file is loaded as a dictionary."""
    config_file = tmp_path / "test.yaml"
    config_file.write_text(
        "name: Germany\ncurrency: EUR\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(yaml_loader, "CONFIG_DIR", tmp_path)

    result = yaml_loader.load_yaml("test.yaml")

    assert result == {
        "name": "Germany",
        "currency": "EUR",
    }


def test_load_missing_file(tmp_path, monkeypatch):
    """Test that loading a nonexistent file raises ConfigurationError."""
    monkeypatch.setattr(yaml_loader, "CONFIG_DIR", tmp_path)

    with pytest.raises(ConfigurationError, match="not found"):
        yaml_loader.load_yaml("missing.yaml")


def test_load_invalid_yaml(tmp_path, monkeypatch):
    """Test that malformed YAML raises ConfigurationError."""
    config_file = tmp_path / "invalid.yaml"
    config_file.write_text(
        "countries:\n  DE: [Germany\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(yaml_loader, "CONFIG_DIR", tmp_path)

    with pytest.raises(ConfigurationError, match="Invalid YAML"):
        yaml_loader.load_yaml("invalid.yaml")


def test_load_empty_yaml(tmp_path, monkeypatch):
    """Test that an empty YAML file raises ConfigurationError."""
    config_file = tmp_path / "empty.yaml"
    config_file.write_text("", encoding="utf-8")

    monkeypatch.setattr(yaml_loader, "CONFIG_DIR", tmp_path)

    with pytest.raises(ConfigurationError, match="dictionary"):
        yaml_loader.load_yaml("empty.yaml")
