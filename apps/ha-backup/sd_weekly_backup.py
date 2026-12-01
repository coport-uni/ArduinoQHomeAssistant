"""Copy the newest Home Assistant automatic backup to the microSD card.

Home Assistant already writes a daily automatic backup -- recorder DB
included, encrypted with HA's own backup password -- but keeps only
three copies on the same eMMC it is backing up. This job runs weekly,
copies the newest of those onto the microSD so copies accumulate on a
second medium, and prunes SD copies older than the retention window.

The job runs unattended, so every failure is also raised as a
persistent notification in Home Assistant: a backup that silently
stopped working is only discovered when it is needed.

Run on the board by ``ha-sd-backup.service`` (see the README next to
this file).
"""

import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

default_source_dir = Path("/home/arduino/ha_config/backups")
default_target_dir = Path("/mnt/sdbackup/ha/weekly")
default_mount_point = Path("/mnt/sdbackup")
default_token_file = Path("/home/arduino/.ha_token")
default_base_url = "http://localhost:8123"
backup_glob = "Automatic_backup_*.tar"
seconds_per_day = 86400

# HA writes one automatic backup per day; anything older than this
# means the daily schedule itself has stopped, which must not be
# hidden by copying a stale file.
max_source_age_days = 2
retention_days = 30
notification_id = "ha_sd_weekly_backup"


def find_newest_backup(source_dir: Path) -> Path:
    """Return the most recently written automatic backup.

    Raises:
        RuntimeError: If no backup exists or the newest is too old.
    """
    candidates = sorted(
        source_dir.glob(backup_glob), key=lambda path: path.stat().st_mtime
    )
    if not candidates:
        raise RuntimeError(f"no {backup_glob} in {source_dir}")
    newest = candidates[-1]
    age_days = (time.time() - newest.stat().st_mtime) / seconds_per_day
    if age_days > max_source_age_days:
        raise RuntimeError(
            f"newest backup {newest.name} is {age_days:.1f} days old; "
            "the daily HA backup schedule may have stopped"
        )
    return newest


def copy_backup(source: Path, target_dir: Path) -> Path:
    """Copy one backup to the SD card and confirm the size matches.

    The copy goes to a temporary name first, so an interrupted run
    never leaves a truncated file that looks like a valid backup.

    Raises:
        RuntimeError: If the copied size differs from the source.
    """
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / source.name
    partial = target_dir / (source.name + ".partial")
    shutil.copy2(source, partial)
    if partial.stat().st_size != source.stat().st_size:
        partial.unlink()
        raise RuntimeError(f"size mismatch copying {source.name}")
    os.replace(partial, target)
    return target


def prune_old_backups(target_dir: Path, keep_days: int) -> list[Path]:
    """Delete SD copies whose backup time is older than ``keep_days``.

    ``copy2`` carries the source mtime over, so the age is that of the
    backup itself, not of the weekly copy.

    Returns:
        The paths that were deleted.
    """
    cutoff = time.time() - keep_days * seconds_per_day
    removed = []
    for path in target_dir.glob(backup_glob):
        if path.stat().st_mtime < cutoff:
            path.unlink()
            removed.append(path)
    for leftover in target_dir.glob("*.partial"):
        leftover.unlink()
    return removed


def notify_failure(base_url: str, token_file: Path, message: str) -> None:
    """Raise a persistent notification in HA; never raise itself."""
    try:
        token = token_file.read_text(encoding="utf-8").strip()
        body = json.dumps(
            {
                "title": "SD weekly backup failed",
                "notification_id": notification_id,
                "message": message,
            }
        )
        request = urllib.request.Request(
            f"{base_url}/api/services/persistent_notification/create",
            data=body.encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        urllib.request.urlopen(request, timeout=15).close()
    except Exception as error:  # noqa: BLE001 -- best effort only.
        print(f"could not notify HA: {error}", file=sys.stderr)


def run_backup(args: argparse.Namespace) -> None:
    """Copy the newest backup and prune old SD copies.

    Raises:
        RuntimeError: If the SD card is not mounted or a step fails.
    """
    # Without the card, /mnt/sdbackup is a plain directory on the
    # nearly full root filesystem; writing there would fill it.
    if not os.path.ismount(args.mount_point):
        raise RuntimeError(f"{args.mount_point} is not mounted")
    source = find_newest_backup(args.source_dir)
    target = copy_backup(source, args.target_dir)
    print(f"copied {source.name} -> {target}")
    for path in prune_old_backups(args.target_dir, args.retention_days):
        print(f"pruned {path.name}")


def main() -> int:
    """Parse arguments, run the job, and report failures to HA."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=default_source_dir)
    parser.add_argument("--target-dir", type=Path, default=default_target_dir)
    parser.add_argument("--mount-point", type=Path, default=default_mount_point)
    parser.add_argument("--retention-days", type=int, default=retention_days)
    parser.add_argument("--token-file", type=Path, default=default_token_file)
    parser.add_argument("--base-url", default=default_base_url)
    args = parser.parse_args()
    try:
        run_backup(args)
    except Exception as error:
        message = f"{type(error).__name__}: {error}"
        print(message, file=sys.stderr)
        notify_failure(args.base_url, args.token_file, message)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
