#!/bin/bash
# Compute Engine startup script: install and run the fruit API on port 8080.
#
# How it gets here: `gcloud compute instances create ... --metadata-from-file=startup-script=scripts\startup-fruit.sh`
# stores this file in the VM's metadata. The Google guest agent on the VM runs it
# as ROOT on EVERY boot (not just the first one), which is why:
#   - no `sudo` is needed anywhere below
#   - the install part is guarded so a reboot doesn't redo it
# Its output goes to the serial console and to Cloud Logging, so you can debug it with:
#   gcloud compute instances get-serial-port-output fruit-vm --zone=us-central1-a
#   (or on the VM: sudo journalctl -u google-startup-scripts.service)

# Bash safety switches (the Linux equivalent of "fail fast"):
#   -e           stop the script as soon as any command fails
#   -u           treat an unset variable as an error (catches typos like $APP_DRI)
#   -x           print each command before running it, so the log shows every step
#   -o pipefail  a pipeline (a | b) fails if ANY part fails, not just the last one
set -euxo pipefail

# Where the app lives on the VM. /opt is the usual Linux place for add-on software.
APP_DIR=/opt/fn-gcp

# ---------------------------------------------------------------------------
# Part 1: install, but only the first time.
# [ ! -d "$APP_DIR" ] means "the folder does NOT exist yet". On the first boot
# it doesn't, so everything inside runs. On later boots the folder is there,
# so this whole block is skipped (the script is "idempotent": safe to run again).
# ---------------------------------------------------------------------------
if [ ! -d "$APP_DIR" ]; then
  # Refresh Debian's package list, then install git and Python's venv module.
  # -y answers "yes" to the install prompt, because nobody is there to type it.
  apt-get update
  apt-get install -y git python3-venv

  # Download the app from the PUBLIC GitHub repo (no login needed).
  # Note: this is the code on GitHub, not what's on your PC. Push before you boot.
  git clone https://github.com/noorff70/fn-gcp.git "$APP_DIR"

  # Create a virtual environment (same idea as .venv on your PC) and install
  # the packages from requirements.txt into it.
  # --no-cache-dir: don't keep downloaded files, which saves disk on a small VM.
  python3 -m venv "$APP_DIR/venv"
  "$APP_DIR/venv/bin/pip" install --no-cache-dir -r "$APP_DIR/requirements.txt"
fi

# ---------------------------------------------------------------------------
# Part 2: write a systemd "unit file" so Linux runs the app as a service.
#
# systemd is Linux's service manager (like Windows Services). A service is
# described by a small text file in /etc/systemd/system/. We create that file
# here, and its name, fruit.service, becomes the service name `fruit`.
#
# How `cat > FILE <<'EOF' ... EOF` works (a "here-document"):
#   cat           prints whatever it receives as input
#   > FILE        sends that output into FILE, creating it or OVERWRITING it
#   <<'EOF'       the input is the lines below, up to a line that is exactly EOF
#   EOF           ends the input. It must be alone on its line, with no spaces.
# So everything between the two EOF lines is copied word for word into the file.
# Java comparison: Files.writeString(path, """ ...text block... """).
#
# Why 'EOF' is in single quotes: bash copies the text EXACTLY, without expanding
# $VARIABLES or `commands` inside it. Without the quotes, a $ in the text would
# be replaced by a bash variable. (That's also why the paths below are written
# out as /opt/fn-gcp instead of using $APP_DIR.)
#
# This part runs on every boot. That's fine: it just rewrites the same file.
#
# The lines between the EOF markers are the unit file itself, so any comment
# there must start with # at the beginning of its own line (systemd's rule).
# ---------------------------------------------------------------------------
cat > /etc/systemd/system/fruit.service <<'EOF'
# --- [Unit]: what the service is and when it may start ---
[Unit]
Description=Fruit FastAPI
# Start only once the network is up, since the app listens on a port.
After=network-online.target

# --- [Service]: how to run it ---
[Service]
# The folder the app runs in. The imports need it: `fruit.main` is found from here.
WorkingDirectory=/opt/fn-gcp
# An environment variable for the app: use the SQLite file in the repo
# (relative to WorkingDirectory). Same as $env:DATABASE_URL in PowerShell.
Environment=DATABASE_URL=data/inventory.db
# The command to run: uvicorn from the venv (no "activate" needed with the full path).
# --host 0.0.0.0 accepts connections from outside the VM, not just from localhost.
# --port 8080 is the port the firewall rule opens.
ExecStart=/opt/fn-gcp/venv/bin/uvicorn fruit.main:app --host 0.0.0.0 --port 8080
# If the app crashes or stops, systemd starts it again.
Restart=always

# --- [Install]: what `systemctl enable` hooks it into ---
[Install]
# Start it during normal multi-user boot (the usual "server is up" state).
WantedBy=multi-user.target
EOF

# ---------------------------------------------------------------------------
# Part 3: tell systemd about the file, then start the service.
# ---------------------------------------------------------------------------
# Re-read all unit files. Needed after creating or changing one.
systemctl daemon-reload
# enable = start automatically on every future boot; --now = also start it right now.
systemctl enable --now fruit

# Handy commands on the VM afterwards:
#   systemctl status fruit         is it running? (shows the last log lines too)
#   journalctl -u fruit -f         follow the app's output (Ctrl+C to stop)
#   curl -s localhost:8080/health  test it from inside the VM
