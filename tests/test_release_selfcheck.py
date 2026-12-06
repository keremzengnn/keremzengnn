"""release-check öz-kontrolü: sürüm senkronu + CHANGELOG + demo QA."""
from pcs7_analyzer import cli, release_selfcheck


def test_version_and_changelog_in_sync():
    assert release_selfcheck.check_version()[0]
    assert release_selfcheck.check_changelog()[0]


def test_mismatch_fails(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.0.1"\n', encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [0.0.2] - 2026-01-01\n", encoding="utf-8")
    ok, detail = release_selfcheck.check_version(tmp_path)
    assert not ok and "0.0.1" in detail
    assert not release_selfcheck.check_changelog(tmp_path)[0]
    assert release_selfcheck.check_version(tmp_path / "yok")[0]          # dosya yok (exe): atlanır


def test_cli_exit_code_and_output(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("PCS7_TEST_PROJECT", raising=False)
    monkeypatch.setattr(release_selfcheck, "check_demo_qa", lambda work=None: (True, "demo"))   # hızlı: demo ayrı testte
    assert cli.main(["release-check"]) == 0
    out = capsys.readouterr().out
    assert "GEÇTİ  sürüm senkronu" in out and "Toplam 3 kontrol, 0 kaldı." in out
    monkeypatch.setattr(release_selfcheck, "check_changelog", lambda root=None: (False, "x"))
    assert cli.main(["release-check", "--self"]) == 1


def test_demo_qa_zero_errors():
    ok, detail = release_selfcheck.check_demo_qa()
    assert ok, detail
