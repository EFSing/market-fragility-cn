import json
from pathlib import Path
import subprocess

import pytest

from scripts.publish_gh_pages import PublishError, main, publish_gh_pages
from scripts.refresh_guard import GuardError


def _git(directory, *args):
    result = subprocess.run(["git", *args], cwd=directory, check=True, capture_output=True,
                            encoding="utf-8", timeout=30)
    return result.stdout.strip()


@pytest.fixture
def local_repos(tmp_path):
    workspace, bare = tmp_path / "workspace", tmp_path / "pages.git"
    workspace.mkdir()
    bare.mkdir()
    _git(workspace, "init", "--quiet", "--template=", "-b", "main")
    _git(workspace, "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
         "commit", "--quiet", "--allow-empty", "-m", "Source")
    _git(bare, "init", "--bare", "--quiet", "--template=")
    _git(workspace, "remote", "add", "origin", "../pages.git")
    return workspace, bare


def test_two_local_bare_publications_replace_root_commit_and_dry_run_preserves_it(publish_page, local_repos):
    workspace, bare = local_repos
    source_head = _git(workspace, "rev-parse", "HEAD")
    health = workspace.parent / "health.json"
    health.write_text(json.dumps({
        "fixture-private-source": {"status": "live", "error": "Traceback /private/application/path",
                                   "fetched_at": "2026-12-07T01:00:00+00:00"},
        "another-source": {"status": "stale"},
    }), encoding="utf-8")

    one = publish_gh_pages(publish_page(), include_health=health, repository=workspace, message="First")
    assert one.pushed and _git(bare, "rev-list", "--count", "gh-pages") == "1"
    public = _git(bare, "show", "gh-pages:health-summary.json")
    assert "private" not in public and "Traceback" not in public
    assert json.loads(public)["status_counts"] == {"live": 1, "cached": 0, "stale": 1, "unavailable": 0}
    assert set(_git(bare, "ls-tree", "--name-only", "gh-pages").splitlines()) == set(one.files)

    second_page = publish_page(extra_text="<p>第二次构建</p>")
    two = publish_gh_pages(second_page, remote_url=str(bare), repository=workspace, message="Second")
    assert two.pushed and two.commit != one.commit
    assert _git(bare, "rev-list", "--count", "gh-pages") == "1"
    assert _git(bare, "rev-list", "--parents", "-1", "gh-pages") == two.commit
    assert _git(bare, "ls-tree", "--name-only", "gh-pages").splitlines() == [".nojekyll", "index.html"]
    assert "第二次构建" in _git(bare, "show", "gh-pages:index.html")

    dry = publish_gh_pages(publish_page(extra_text="<p>干跑候选</p>"), remote_url=str(bare),
                          repository=workspace, message="Dry run", dry_run=True)
    assert not dry.pushed and dry.commit != two.commit
    assert _git(bare, "rev-parse", "gh-pages") == two.commit
    assert _git(workspace, "branch", "--show-current") == "main"
    assert _git(workspace, "rev-parse", "HEAD") == source_head
    assert _git(workspace, "status", "--porcelain") == ""


def test_dry_run_needs_no_remote_and_paths_are_isolated(tmp_path, publish_page, monkeypatch):
    from scripts import publish_gh_pages as publisher

    temporary_root = tmp_path / "scratch"
    temporary_root.mkdir()
    monkeypatch.setattr(publisher, "scratch_parent", lambda: temporary_root)
    page = publish_page()
    report = publish_gh_pages(page, remote="not-configured", repository=tmp_path, dry_run=True)
    assert not report.pushed and set(report.files) == {"index.html", ".nojekyll"}
    assert list(temporary_root.iterdir()) == []
    assert not (tmp_path / ".git").exists()


def test_failed_local_publish_cleans_up_without_touching_source_state(publish_page, local_repos, monkeypatch):
    from scripts import publish_gh_pages as publisher

    workspace, bare = local_repos
    source_head = _git(workspace, "rev-parse", "HEAD")
    original_git = publisher._git
    scratch = workspace.parent / "isolated"
    scratch.mkdir()

    def fail(directory, operation, *args, **kwargs):
        if operation == "覆盖推送静态分支":
            assert Path(directory).is_relative_to(scratch)
            raise PublishError("模拟本地推送失败")
        return original_git(directory, operation, *args, **kwargs)

    monkeypatch.setattr(publisher, "scratch_parent", lambda: scratch)
    monkeypatch.setattr(publisher, "_git", fail)
    with pytest.raises(PublishError, match="模拟"):
        publish_gh_pages(publish_page(), remote_url=str(bare), repository=workspace)
    assert list(scratch.iterdir()) == []
    assert _git(workspace, "rev-parse", "HEAD") == source_head
    assert _git(bare, "for-each-ref", "refs/heads/gh-pages") == ""


def test_publisher_rejects_invalid_page_and_dangerous_branch(publish_page, local_repos):
    workspace, bare = local_repos
    invalid = publish_page(omit_section="rates")
    with pytest.raises(GuardError, match="20"):
        publish_gh_pages(invalid, remote_url=str(bare), repository=workspace)
    for branch in ("main", "master", "refs/heads/gh-pages", "HEAD", "a..b", "@{-1}"):
        with pytest.raises(PublishError):
            publish_gh_pages(publish_page(), branch=branch, repository=workspace, dry_run=True)
    assert _git(bare, "for-each-ref", "refs/heads") == ""


def test_publisher_cli_dry_run_succeeds_without_network(publish_page, tmp_path, monkeypatch, capsys):
    with monkeypatch.context() as cli:
        cli.chdir(tmp_path)
        assert main(["--html", str(publish_page()), "--dry-run"]) == 0
        assert "干跑通过" in capsys.readouterr().out
        assert main(["--html", str(tmp_path / "missing.html"), "--dry-run"]) != 0
