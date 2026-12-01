# Home Assistant backups

Four layers, from most to least frequent:

| Layer | Where | What | Retention | Encryption |
|---|---|---|---|---|
| HA daily automatic backup | board eMMC, `ha_config/backups/` | full (DB included) | 3 copies | HA's backup password |
| Weekly SD copy (this folder) | microSD, `/mnt/sdbackup/ha/weekly/` | copy of the newest daily backup | 30 days | HA's backup password |
| Manual snapshot | PC `%USERPROFILE%\HA_backups\` and microSD `/mnt/sdbackup/ha/snapshots/` | `ha_config` tarball (DB included) | kept by hand | GPG AES256, backup passphrase |
| Config archive in git | `backups/ha/*.tar.gz.gpg` in this repo | config only, no DB or logs | git history | GPG AES256, backup passphrase |

The repository is public. Only GPG ciphertext may be committed, and the
backup passphrase lives outside the repo
(`%USERPROFILE%\.ha_backup_passphrase` on the PC, plus the owner's
password manager). HA's own backup password is stored inside
`.storage/backup`, so the GPG config archive is also the way to recover
it.

## Weekly SD copy

`sd_weekly_backup.py` runs from `ha-sd-backup.timer` every Sunday at
06:00 KST, after HA's daily backup. It:

1. refuses to run unless `/mnt/sdbackup` is a mountpoint (without the
   card it is a directory on the nearly full root filesystem);
2. copies the newest `Automatic_backup_*.tar`, which must be under two
   days old, through a `.partial` name and checks the size;
3. deletes SD copies whose backup time is older than 30 days;
4. on any failure, raises a persistent notification in HA
   (`notification_id: ha_sd_weekly_backup`).

The microSD is mounted from `/etc/fstab`:

```
UUID=9016-4EF8 /mnt/sdbackup vfat rw,uid=arduino,gid=arduino,umask=077,nofail,x-systemd.device-timeout=10s 0 0
```

Install on the board:

```bash
mkdir -p ~/ha-backup
cp sd_weekly_backup.py ~/ha-backup/
sudo cp ha-sd-backup.service ha-sd-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ha-sd-backup.timer
sudo systemctl start ha-sd-backup.service   # one run by hand
journalctl -u ha-sd-backup.service -n 20
```

## Restoring

Decrypt a GPG archive (snapshot or config):

```bash
gpg --batch --pinentry-mode loopback \
    --passphrase-file ~/.ha_backup_passphrase \
    -d ha_config_<stamp>.tar.gz.gpg | tar -xz -C <restore dir>
```

Restore a snapshot onto the board with HA stopped
(`sudo systemctl stop home-assistant`), replacing
`/home/arduino/ha_config`. An HA automatic backup (`.tar`) is restored
from the HA UI (Settings > System > Backups > Upload backup) with HA's
backup password.

Rolling back the 2026.11 update: remove the systemd drop-in
`/etc/systemd/system/home-assistant.service.d/venv314.conf`, restore
the pre-update snapshot (the `.storage` migrations are one-way), and
start HA. The old Python 3.13 venv stays at `/home/arduino/ha_venv`.
