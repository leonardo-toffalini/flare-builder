"""Path helpers and proxy / front-matter filtering."""

from __future__ import annotations

from pathlib import Path

from flare_builder.paths import (
    content_rel_to_web_path,
    is_proxy_or_front_matter,
    path_to_help_system,
    web_path_to_href,
)
from flare_builder.project import project_path, resolve_project_root


def test_is_proxy_or_front_matter() -> None:
    assert is_proxy_or_front_matter(None) is True
    assert is_proxy_or_front_matter("") is True
    assert is_proxy_or_front_matter("Content/Guides/FooProxy.htm") is True
    assert is_proxy_or_front_matter("Content/Guides/FooProxy_DoNotEdit.htm") is True
    assert is_proxy_or_front_matter("TitlePage.htm") is True
    assert is_proxy_or_front_matter("TableOfContents.htm") is True
    assert is_proxy_or_front_matter("table-of-contents.htm") is True
    # Stem must end with Proxy / Proxy_DoNotEdit — "proxy" mid-name is a real topic.
    assert is_proxy_or_front_matter("Content/Guides/add-proxy-object.htm") is False
    assert is_proxy_or_front_matter("guides/shared/proxy-settings.htm") is False


def test_content_rel_to_web_path_lower(tmp_path: Path) -> None:
    project = tmp_path
    topic = project / "Content" / "Guides" / "FeatureGuide" / "Foo.htm"
    topic.parent.mkdir(parents=True)
    topic.write_text("<html/>", encoding="utf-8")
    assert (
        content_rel_to_web_path(project, topic, make_lower=True)
        == "guides/featureguide/foo.htm"
    )
    assert (
        content_rel_to_web_path(project, topic, make_lower=False)
        == "Guides/FeatureGuide/Foo.htm"
    )


def test_path_to_help_system_and_href() -> None:
    assert path_to_help_system("guides/featureguide/foo.htm") == "../../"
    assert path_to_help_system("index.htm") == ""
    assert web_path_to_href("guides/foo.htm") == "/guides/foo.htm"
    assert web_path_to_href("/guides/foo.htm") == "/guides/foo.htm"


def test_project_path_and_resolve_root(tmp_path: Path) -> None:
    (tmp_path / "en.flprj").write_text("<Project/>", encoding="utf-8")
    content = tmp_path / "Content" / "a.htm"
    content.parent.mkdir(parents=True)
    content.write_text("x", encoding="utf-8")
    assert resolve_project_root(tmp_path) == tmp_path.resolve()
    assert project_path(tmp_path, "/Content/a.htm") == content.resolve()
    assert project_path(tmp_path, "Content/a.htm") == content.resolve()
