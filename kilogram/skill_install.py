from __future__ import annotations

import logging
import os
import platform
import sys
import tempfile
from collections.abc import Callable, Iterator
from importlib import resources
from pathlib import Path

logger = logging.getLogger(__name__)

BUNDLED_SKILL = "structured_report_bundled.md"
DEFAULT_SKILL_FILENAME = "structured_report.md"

# Override any target: e.g. KILOGRAM_SKILL_PATH_KILOCODE=/path/to/SKILL.md
_ENV_PREFIX = "KILOGRAM_SKILL_PATH_"


def _home() -> Path:
    return Path.home()


def _xdg_config() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", _home() / ".config"))


def _mac_support(name: str) -> Path:
    return _home() / "Library" / "Application Support" / name


def _win_roaming() -> Path:
    return Path(os.environ.get("APPDATA", _home() / "AppData" / "Roaming"))


def _kilocode_skill_path() -> Path:
    return _home() / ".kilocode" / "skills" / "structured_report" / "SKILL.md"


def _cursor_skill_path() -> Path:
    return _home() / ".cursor" / "skills" / DEFAULT_SKILL_FILENAME


def _claude_skill_path() -> Path:
    return _home() / ".claude" / "skills" / DEFAULT_SKILL_FILENAME


def _antigravity_skill_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return _mac_support("Antigravity") / "skills" / DEFAULT_SKILL_FILENAME
    if system == "Windows":
        return _win_roaming() / "Antigravity" / "skills" / DEFAULT_SKILL_FILENAME
    return _xdg_config() / "antigravity" / "skills" / DEFAULT_SKILL_FILENAME


def _trae_skill_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return _mac_support("Trae") / "skills" / DEFAULT_SKILL_FILENAME
    if system == "Windows":
        return _win_roaming() / "Trae" / "skills" / DEFAULT_SKILL_FILENAME
    return _xdg_config() / "trae" / "skills" / DEFAULT_SKILL_FILENAME


# Best-effort paths; tool vendors change layouts—use KILOGRAM_SKILL_PATH_<TARGET> to override.
_SKILL_TARGETS: dict[str, Callable[[], Path]] = {
    "kilocode": _kilocode_skill_path,
    "cursor": _cursor_skill_path,
    "claude": _claude_skill_path,
    "antigravity": _antigravity_skill_path,
    "trae": _trae_skill_path,
}

_ALIASES: dict[str, str] = {
    "kilo": "kilocode",
    "claude-code": "claude",
    "cc": "claude",
}


def list_skill_target_names() -> list[str]:
    return sorted(_SKILL_TARGETS.keys())


def _resolve_target_key(name: str) -> str:
    key = name.strip().lower()
    return _ALIASES.get(key, key)


def resolve_install_path(target: str) -> Path:
    """Resolve destination file path for a logical target name."""
    key = _resolve_target_key(target)
    env_key = _ENV_PREFIX + key.upper().replace("-", "_")
    env = os.environ.get(env_key)
    if not env and key == "kilocode":
        env = os.environ.get(_ENV_PREFIX + "KILO")
    if env:
        return Path(env).expanduser()
    if key not in _SKILL_TARGETS:
        raise ValueError(f"Unknown install target {target!r}. Use --list-skill-targets.")
    return _SKILL_TARGETS[key]()


def _bundled_skill_text() -> str:
    return resources.files("kilogram").joinpath(BUNDLED_SKILL).read_text(encoding="utf-8")


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        prefix=path.name + ".",
        dir=str(path.parent),
        text=True,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        Path(tmp).replace(path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def install_to_path(dest: Path, *, dry_run: bool) -> None:
    text = _bundled_skill_text()
    if dry_run:
        logger.info("[dry-run] would write %s (%d bytes)", dest, len(text.encode("utf-8")))
        return
    _atomic_write(dest, text)
    logger.info("Installed skill → %s", dest)


def expand_install_targets(names: list[str]) -> Iterator[tuple[str, Path]]:
    for raw in names:
        token = raw.strip()
        if not token:
            continue
        if token.lower() == "all":
            for key in list_skill_target_names():
                yield key, resolve_install_path(key)
            continue
        key = _resolve_target_key(token)
        yield key, resolve_install_path(token)


def print_target_table() -> None:
    sys.stdout.write(
        f"Platform: {platform.system()} {platform.release()}\n"
        f"Override env: {_ENV_PREFIX}<TARGET> e.g. {_ENV_PREFIX}KILOCODE={_kilocode_skill_path()}\n\n"
    )
    for name in list_skill_target_names():
        path = resolve_install_path(name)
        sys.stdout.write(f"  {name:14} → {path}\n")


def run_install(*, targets: list[str], dry_run: bool) -> int:
    if not targets:
        logger.error("No targets given. Example: kilogram --install-skill kilocode")
        return 2
    try:
        seen: set[Path] = set()
        for _key, path in expand_install_targets(targets):
            if path in seen:
                continue
            seen.add(path)
            install_to_path(path, dry_run=dry_run)
    except ValueError as e:
        logger.error("%s", e)
        return 2
    except (OSError, FileNotFoundError) as e:
        logger.error("Install failed: %s", e)
        return 1
    return 0
