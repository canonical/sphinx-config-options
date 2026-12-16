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

"""Integration tests for sphinx-config-options extension."""

# Ignore import organization warnings
# ruff: noqa: PLC0415

import shutil
import subprocess
import sys
from io import StringIO
from pathlib import Path
from typing import cast

import bs4
import pytest
from sphinx.testing.util import SphinxTestApp

# Add the extension to the path
sys.path.insert(0, str(Path(__file__).parents[2] / "sphinx_config_options"))


def test_extension_can_be_imported():
    """Test that the extension can be imported without errors."""
    try:
        import sphinx_config_options

        assert hasattr(sphinx_config_options, "setup")
        assert callable(sphinx_config_options.setup)
    except ImportError as e:
        pytest.fail(f"Failed to import sphinx_config_options: {e}")


def test_extension_setup_function():
    """Test that the setup function returns correct metadata."""
    from unittest.mock import Mock, patch

    import sphinx_config_options

    app_mock = Mock()
    app_mock.add_domain = Mock()

    with patch("sphinx_config_options.common.add_css") as mock_add_css:
        with patch("sphinx_config_options.common.add_js") as mock_add_js:
            result = sphinx_config_options.setup(app_mock)

    assert "version" in result
    assert "parallel_read_safe" in result
    assert "parallel_write_safe" in result
    assert result["parallel_read_safe"] is True
    assert result["parallel_write_safe"] is True


@pytest.fixture
def example_project(request) -> Path:
    """Create a temporary example project for testing."""
    project_root = request.config.rootpath
    example_dir = project_root / "tests/integration/example"

    # Copy the project into the test's own temporary dir, to avoid clobbering
    # the sources.
    target_dir = Path().resolve() / "example"
    shutil.copytree(example_dir, target_dir, dirs_exist_ok=True)

    return target_dir


@pytest.mark.slow
def test_config_options_integration(example_project):
    """Test that the config options extension builds correctly."""
    build_dir = example_project / "_build"
    subprocess.check_call(
        ["sphinx-build", "-b", "html", "-W", example_project, build_dir],
    )

    index = build_dir / "index.html"

    # Rename the test output to something more meaningful
    shutil.copytree(
        build_dir, build_dir.parents[1] / ".test_output", dirs_exist_ok=True
    )

    soup = bs4.BeautifulSoup(index.read_text(), features="lxml")
    shutil.rmtree(example_project)  # Delete copied source

    # Check that config option elements exist
    config_option = soup.find(class_="configoption")
    if not config_option:
        pytest.fail("Config option directive output not found in document.")

    # Check that the option key is present
    key_element = cast(bs4.Tag, config_option).find(class_="key")
    if not key_element:
        pytest.fail("Config option key not found in output.")

    # Check that CSS was included
    css_links = soup.find_all("link", {"rel": "stylesheet"})
    css_hrefs = [cast(bs4.Tag, link).get("href") for link in css_links]
    assert any("config-options.css" in cast(str, href) for href in css_hrefs), (
        "CSS file not included"
    )


def build_options(srcdir, source, *, parallel=0, **settings):
    """Build an isolated project in this process and capture parser diagnostics."""
    srcdir.mkdir()
    (srcdir / "conf.py").write_text("extensions = ['sphinx_config_options']\n")
    (srcdir / "index.rst").write_text("Options\n=======\n\n" + source)
    if parallel:
        # Sphinx 7 only reads in parallel with more than five source documents.
        for number in range(5):
            (srcdir / f"extra{number}.rst").write_text(
                f":orphan:\n\n.. config:option:: extra{number}\n"
                "   :shortdesc: Another mode\n   :mode_id: slow\n"
            )
    warnings = StringIO()
    app = SphinxTestApp(
        srcdir=srcdir, confoverrides=settings, warning=warnings, parallel=parallel
    )
    try:
        app.build()
        html = (Path(app.outdir) / "index.html").read_text()
        return bs4.BeautifulSoup(html, "lxml"), warnings.getvalue()
    finally:
        app.cleanup()


@pytest.mark.slow
def test_configured_summary(tmp_path):
    """Use a required summary and ordered metadata on the standard directive."""
    page, warnings = build_options(
        tmp_path / "summary",
        """.. config:option:: audio/playback
   :summary: Verify audio playback
   :category_id: audio
   :unit: job
""",
        config_options_summary_field="summary",
        config_options_fields={"unit": "Unit type", "category_id": "Category ID"},
        config_options_show_key_row=False,
    )
    assert not warnings
    header = page.select(".basicinfo .shortdesc")[0]
    assert header.get_text(strip=True) == "Verify audio playback"
    assert [row.get_text(" ", strip=True) for row in page.select(".fields tr")] == [
        "Unit type: job",
        "Category ID: audio",
    ]


@pytest.mark.slow
def test_summary_only_is_application_local(tmp_path):
    """Renaming the summary alone preserves default fields and other apps."""
    source = ".. config:option:: mode\n   :{}: Select a mode\n   :type: string\n"
    custom = build_options(
        tmp_path / "custom",
        source.format("brief-description"),
        config_options_summary_field="brief-description",
    )
    default = build_options(tmp_path / "default", source.format("shortdesc"))
    for page, warnings in (custom, default):
        assert not warnings
        assert [row.get_text(" ", strip=True) for row in page.select(".fields tr")] == [
            "Key: mode",
            "Type: string",
        ]


@pytest.mark.slow
@pytest.mark.parametrize(
    ("options", "diagnostic"),
    [
        (":type: string", "No output was generated"),
        (":shortdesc: Old", 'unknown option: "shortdesc"'),
        (":summary: New\n   :shortdesc: Old", 'unknown option: "shortdesc"'),
    ],
)
def test_summary_is_required_without_alias(tmp_path, options, diagnostic):
    """Only the configured field can supply the description."""
    page, warnings = build_options(
        tmp_path / "invalid",
        f".. config:option:: mode\n   {options}\n",
        config_options_summary_field="summary",
    )
    assert diagnostic in warnings
    assert not page.select(".configoption")


@pytest.mark.slow
def test_fields_are_application_local(tmp_path):
    """Custom names, labels and order must not change the next application's defaults."""
    custom, warnings = build_options(
        tmp_path / "custom",
        """.. config:option:: mode client
   :shortdesc: Select a mode
   :restart-required: yes
   :mode_id: fast

See :config:option:`client:mode`.
""",
        config_options_fields={"mode_id": "Mode ID", "restart-required": "Restart"},
        config_options_show_key_row=False,
        parallel=2,
    )
    assert not warnings
    assert [row.get_text(" ", strip=True) for row in custom.select(".fields tr")] == [
        "Mode ID: fast",
        "Restart: yes",
    ]
    assert custom.select(".basicinfo .key")[0].get_text(strip=True) == "mode"
    assert custom.find(id="client:mode")
    assert custom.select(".configref")[0]["href"] == "#client:mode"
    index = (tmp_path / "custom/_build/html/config-options.html").read_text()
    assert "index.html#client:mode" in index
    assert "extra4.html#server:extra4" in index

    defaults, warnings = build_options(
        tmp_path / "defaults",
        """.. config:option:: mode
   :shortdesc: Select a *mode*
   :scope: local
   :required: yes
   :managed: no
   :resource: group
   :readonly: no
   :condition: enabled
   :liveupdate: yes
   :initialvaluedesc: unset
   :defaultdesc: automatic
   :default: fast
   :type: string

   Use ``fast`` for quick startup.

See :config:option:`mode`.
""",
    )
    assert not warnings
    assert defaults.find(id="server:mode")
    assert defaults.select(".basicinfo .shortdesc em")[0].get_text() == "mode"
    assert defaults.select(".details > p code.literal")[0].get_text() == "fast"
    assert defaults.select(".configref")[0]["href"] == "#server:mode"
    assert [row.get_text(" ", strip=True) for row in defaults.select(".fields tr")] == [
        "Key: mode",
        "Type: string",
        "Default: fast",
        "Default: automatic",
        "Initial value: unset",
        "Live update: yes",
        "Condition: enabled",
        "Read-only: no",
        "Resource: group",
        "Managed: no",
        "Required: yes",
        "Scope: local",
    ]


@pytest.mark.slow
@pytest.mark.parametrize("fields", [None, {}])
def test_no_rows_keeps_body(tmp_path, fields):
    """Hiding the only row leaves the details content and header intact."""
    page, warnings = build_options(
        tmp_path / "body",
        """.. config:option:: mode
   :shortdesc: Select a mode

   More information.
""",
        config_options_fields=fields,
        config_options_show_key_row=False,
    )
    assert not warnings
    assert not page.select(".fields")
    summary = page.select(".basicinfo .shortdesc")[0]
    assert summary.get_text(strip=True) == "Select a mode"
    assert "More information." in page.select(".details")[0].get_text()


@pytest.mark.slow
@pytest.mark.parametrize(
    ("fields", "name"), [({"mode": "Mode"}, "type"), ({}, "type"), (None, "unknown")]
)
def test_unknown_fields(tmp_path, fields, name):
    """Docutils rejects fields outside the effective mapping."""
    page, warnings = build_options(
        tmp_path / "unknown",
        f".. config:option:: mode\n   :shortdesc: Select a mode\n   :{name}: fast\n",
        config_options_fields=fields,
    )
    assert f'unknown option: "{name}"' in warnings
    assert not page.select(".configoption")


@pytest.mark.slow
def test_custom_fields_require_shortdesc(tmp_path):
    """Custom metadata cannot replace the required description."""
    page, warnings = build_options(
        tmp_path / "missing",
        ".. config:option:: mode\n   :category: general\n",
        config_options_fields={"category": "Category"},
    )
    assert "No output was generated" in warnings
    assert not page.select(".configoption")
