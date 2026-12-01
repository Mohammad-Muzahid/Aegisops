import pytest

from aegisops_mcp.core.errors import PathNotAllowedError
from aegisops_mcp.core.sandbox import resolve_file, resolve_repo, walk
from tests.conftest import SHOP


def test_repo_inside_root_resolves(settings):
    assert resolve_repo(str(SHOP), settings) == SHOP.resolve()
    assert resolve_repo("shop", settings) == SHOP.resolve()  # relative to the first root


@pytest.mark.parametrize("bad", ["/etc", "../../..", "shop/../../..", "/usr", "shop\x00"])
def test_paths_outside_roots_are_refused(settings, bad):
    with pytest.raises(PathNotAllowedError):
        resolve_repo(bad, settings)


@pytest.mark.parametrize("bad", ["../conftest.py", "/etc/passwd", "shop/../../conftest.py"])
def test_files_outside_the_repo_are_refused(bad):
    with pytest.raises(PathNotAllowedError):
        resolve_file(SHOP.resolve(), bad)


def test_secret_files_are_never_read_or_listed(tmp_path):
    (tmp_path / ".env").write_text("KEY=1")
    (tmp_path / "server.pem").write_text("x")
    (tmp_path / "app.py").write_text("x = 1")
    with pytest.raises(PathNotAllowedError):
        resolve_file(tmp_path, ".env")
    assert [p.name for p in walk(tmp_path, 100)] == ["app.py"]


def test_symlink_escape_is_refused(tmp_path):
    (tmp_path / "link").symlink_to("/etc")
    with pytest.raises(PathNotAllowedError):
        resolve_file(tmp_path, "link/passwd")
    assert walk(tmp_path, 100) == []
