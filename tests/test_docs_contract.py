from pathlib import Path

from click.testing import CliRunner

from chatclash import __version__
from chatclash.cli import main


def _text_block(path: str) -> str:
    text = Path(path).read_text(encoding="utf-8")
    marker = "```text\n"
    assert marker in text, path
    return text.split(marker, 1)[1].split("\n```", 1)[0].strip()


def test_mkdocs_material_renderer_and_public_docs_contract():
    mkdocs = Path("mkdocs.yml").read_text(encoding="utf-8")
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")

    assert "site_url: https://arch.gh.wzhecnu.cn/ChatClash/" in mkdocs
    assert "repo_url: https://github.com/ChatArch/ChatClash" in mkdocs
    assert "mkdocs-static-i18n" in pyproject
    assert "mkdocs-material>=9.5,<9.7" in pyproject
    assert "chatstyle>=0.2.0,<0.3.0" in pyproject
    assert "chatenv>=0.2.17,<0.3.0" in pyproject

    assert "pymdownx.emoji" in mkdocs
    assert "emoji_index: !!python/name:material.extensions.emoji.twemoji" in mkdocs
    assert "emoji_generator: !!python/name:material.extensions.emoji.to_svg" in mkdocs

    assert "index.md" in mkdocs
    assert Path("docs/index.md").exists()
    assert Path("docs/index.en.md").exists()
    assert Path("docs/cli-tree.md").exists()
    assert Path("docs/cli-tree.en.md").exists()
    for stem in ("installation", "configuration", "operations", "provider", "cli-design", "release"):
        assert Path(f"docs/{stem}.md").exists()
        assert Path(f"docs/{stem}.en.md").exists()
        assert f"{stem}.md" in mkdocs
    assert not Path("docs/cli-cleanup-refactor.md").exists()
    for label in ("安装与依赖", "配置与 ChatEnv", "运行与维护"):
        assert label in mkdocs

    for path in ["docs/index.md", "docs/index.en.md", "docs/cli-tree.md", "docs/cli-tree.en.md"]:
        text = Path(path).read_text(encoding="utf-8")
        assert "ChatClash" in text
        assert "--tree" in text
        assert "--tree-brief" in text


def test_documented_trees_match_registered_full_and_brief_output():
    full = CliRunner().invoke(main, ["--tree"])
    brief = CliRunner().invoke(main, ["--tree-brief"])

    assert full.exit_code == 0, full.output
    assert brief.exit_code == 0, brief.output
    for path in ["README.md", "docs/cli-tree.md", "docs/cli-tree.en.md"]:
        assert _text_block(path) == full.output.strip(), path
    for path in ["README.en.md", "docs/index.md"]:
        assert _text_block(path) == brief.output.strip(), path


def test_installation_guides_pin_current_release():
    for language in ("", ".en"):
        readme = Path(f"README{language}.md").read_text(encoding="utf-8")
        install = Path(f"docs/installation{language}.md").read_text(encoding="utf-8")
        windows = Path(f"docs/windows{language}.md").read_text(encoding="utf-8")
        for text in (readme, install):
            assert f"chatclash=={__version__}" in text
            assert f"v{__version__}/scripts/install.sh" in text
        for text in (readme, install, windows):
            assert f"v{__version__}/scripts/install.ps1" in text
        assert "chatenv>=0.2.17,<0.3.0" in install


def test_provider_guides_cover_profile_login_subscription_and_checkin():
    for language in ("", ".en"):
        readme = Path(f"README{language}.md").read_text(encoding="utf-8")
        index = Path(f"docs/index{language}.md").read_text(encoding="utf-8")
        guide = Path(f"docs/provider{language}.md").read_text(encoding="utf-8")
        assert f"(docs/provider{language}.md)" in readme
        assert "(provider.md)" in index
        for command in ("login", "status", "account", "subscription", "checkin", "logout"):
            assert f"provider {command}" in guide
        for text in (readme, guide):
            assert "chatclash provider -e xmrth subscription --json -I" in text
            assert "chatenv test -t xmrth" in text
            assert "Clash Neo" in text
            assert "sub update" in text
        assert "chatenv test -t chatclash --profile xmrth" in guide
        assert "GET /user" in guide
        assert 'ProviderAccount("xmrth").subscription_links()' in guide
        for field in ("authenticated", "primary_available", "backup_available"):
            assert f"`{field}`" in guide
        assert "--no-save" in guide
        assert "already_checked_in" in guide


def test_no_literal_material_icon_tokens_in_source_docs():
    for path in Path("docs").glob("*.md"):
        text = path.read_text(encoding="utf-8")
        assert ":material-" not in text, path


def test_operations_documents_only_non_echoing_authenticated_proxy_exports():
    for path in (Path("docs/operations.md"), Path("docs/operations.en.md")):
        text = path.read_text(encoding="utf-8")
        assert 'eval "$(chatclash proxy env)"' not in text
        assert 'eval "$(chatclash proxy env --no-mask -I)"' in text
        assert "(\n  set +x\n  eval" in text
        assert "Do not print unmasked exports separately" in text or "不要单独打印未脱敏导出" in text
    for path in (Path("docs/configuration.md"), Path("docs/configuration.en.md"), Path("docs/operations.md"), Path("docs/operations.en.md")):
        assert "127.0.0.1:9090" in path.read_text(encoding="utf-8")
