"""Toolchain discovery must work on clean CI runners, not only this workspace."""
import runpy
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_explicit_java_home_does_not_probe_missing_local_fallback(tmp_path, monkeypatch):
    java = tmp_path / 'explicit-jdk'
    monkeypatch.setenv('JAVA_HOME', str(java))
    original = Path.glob
    def empty_fallback(path, pattern):
        if path == Path('/opt/data/profiles/ada/tools/android/jdk'):
            return iter(())
        return original(path, pattern)
    monkeypatch.setattr(Path, 'glob', empty_fallback)
    module = runpy.run_path(str(ROOT / 'apps/android/build.py'))
    assert module['JDK'] == java
