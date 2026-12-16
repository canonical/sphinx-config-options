# This file is part of sphinx-config-options.
#
# Copyright 2025 Canonical Ltd.
#
# This program is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License version 3, as published by the Free
# Software Foundation.
#
# This program is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranties of MERCHANTABILITY, SATISFACTORY
# QUALITY, or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public
# License for more details.
#
# You should have received a copy of the GNU General Public License along with
# this program.  If not, see <http://www.gnu.org/licenses/>.

"""Adds the extension's domain and static resources to Sphinx."""

import re
from typing import cast

from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.errors import ConfigError
from sphinx.util.typing import ExtensionMetadata

from sphinx_config_options import common
from sphinx_config_options.directive import ConfigOption, ObjDescT, option_spec_for
from sphinx_config_options.domain import ConfigDomain

try:
    from ._version import __version__
except ImportError:  # pragma: no cover
    from importlib.metadata import version, PackageNotFoundError

    try:
        __version__ = version("sphinx-config-options")
    except PackageNotFoundError:
        __version__ = "dev"


def _configure_options(app: Sphinx, config: Config) -> None:
    """Configure this application's directive before Docutils parses options."""
    if not isinstance(config.config_options_show_key_row, bool):
        raise ConfigError("config_options_show_key_row must be a boolean")

    summary = config.config_options_summary_field
    if (
        not isinstance(summary, str)
        or summary != summary.lower()
        or not re.fullmatch(r"[\w.-]+", summary)
    ):
        raise ConfigError(
            "config_options_summary_field must be a non-empty name using "
            "lowercase letters, digits, underscores, dots or hyphens"
        )

    fields = config.config_options_fields
    if fields is None and summary == ConfigOption.summary_field:
        return
    if fields is None:
        labels = ConfigOption.optional_fields
    elif isinstance(fields, dict):
        labels = _validate_fields(cast(dict[object, object], fields))
    else:
        raise ConfigError("config_options_fields must be a dictionary or None")

    if summary in labels:
        raise ConfigError(
            f"config_options_summary_field {summary!r} conflicts with an optional field"
        )

    class ConfiguredOption(ConfigOption[ObjDescT]):
        summary_field = summary
        optional_fields = labels
        option_spec = option_spec_for(optional_fields, summary_field)

    # Let Sphinx report a conflict rather than replace another extension's directive.
    app.add_directive_to_domain("config", "option", ConfiguredOption, override=False)


def _validate_fields(fields: dict[object, object]) -> dict[str, str]:
    """Validate and copy optional fields in their configured order."""
    labels: dict[str, str] = {}
    for name, label in fields.items():
        if (
            not isinstance(name, str)
            or not name
            or name != name.lower()
            or ":" in name
            or any(char.isspace() for char in name)
        ):
            raise ConfigError(
                f"Invalid config_options_fields name {name!r}: expected a lowercase "
                "string without whitespace or colons"
            )
        if name == "shortdesc":
            raise ConfigError("config_options_fields cannot redefine shortdesc")
        if not isinstance(label, str) or not label.strip():
            raise ConfigError(
                f"config_options_fields label for {name!r} must be a non-empty string"
            )
        labels[name] = label

    return labels


def setup(app: Sphinx) -> ExtensionMetadata:
    """Set up the sphinx-config-options extension."""
    app.add_domain(ConfigDomain)
    app.add_config_value(
        "config_options_summary_field",
        default=ConfigOption.summary_field,
        rebuild="env",
        types=[str],
    )
    app.add_config_value(
        "config_options_fields", default=None, rebuild="env", types=[dict, type(None)]
    )
    app.add_config_value(
        "config_options_show_key_row", default=True, rebuild="env", types=[bool]
    )
    app.connect("config-inited", _configure_options)  # type: ignore[reportUnknownMemberType]

    common.add_css(app, "config-options.css")
    common.add_js(app, "config-options.js")

    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }


__all__ = ["__version__", "setup"]
