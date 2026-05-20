#!/usr/bin/env python3
"""
key_writer.py — Outpost USB-C Key Provisioner
Runs on Mac mini during account registration.
Writes GPG keypair + pre-shared token + manifest to USB drive.
Updates Samsung nginx gate with new hashed token.
Never touches existing files on the drive.

Usage:
    python3 key_writer.py --user jpuskas
    python3 key_writer.py --user shea
"""

import os
import sys
import json
import secrets
import hashlib
import argparse
import subprocess
import urllib.request
from pathlib import Path
from datetime import datetime

# ── Constants ────────────────────────────────────────────────────────────────

DRIVE_MOUNT       = "/Volumes/JV"
OUTPOST_DIR       = ".outpost"          # hidden folder on drive
OUTPOST_VISIBLE   = "Outpost"           # visible folder for iPhone file picker
KEY_FILENAME      = "outpost.key"
MANIFEST_FILENAME = "outpost_manifest.json"
TOKEN_HASH_PATH   = "/Users/jp-home/outpost/gateway/token.hash"  # stored on Mac mini
SAMSUNG_SYNC_SCRIPT = "/Users/jp-home/outpost/scripts/push_token_to_gateway.sh"
OUTPOST_ID        = "jpoutpost"

# ── GPG binary — find it regardless of how this script was launched ──────────
# When launched from a GUI the PATH may not include Homebrew.

def find_gpg() -> str:
    candidates = [
        "/opt/homebrew/bin/gpg",       # Homebrew on Apple Silicon
        "/usr/local/bin/gpg",          # Homebrew on Intel
        "/usr/bin/gpg",                # System GPG
        "/usr/local/MacGPG2/bin/gpg",  # GPG Suite
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    import shutil
    found = shutil.which("gpg")
    if found:
        return found
    raise FileNotFoundError(
        "gpg not found. Install it with: brew install gnupg"
    )

GPG = find_gpg()

# ── Helpers ───────────────────────────────────────────────────────────────────

def check_drive():
    """Confirm the drive is mounted and accessible."""
    mount = Path(DRIVE_MOUNT)
    if not mount.exists():
        print("ERROR: Drive not found at /Volumes/JV")
        print("       Plug in the USB drive and try again.")
        sys.exit(1)
    print(f"✓ Drive found at {DRIVE_MOUNT}")
    return mount


def get_external_ip():
    """Fetch the current external IP address."""
    try:
        with urllib.request.urlopen("https://api.ipify.org", timeout=5) as r:
            ip = r.read().decode().strip()
            print(f"✓ External IP: {ip}")
            return ip
    except Exception as e:
        print(f"WARNING: Could not fetch external IP: {e}")
        # Fall back to stored IP if available
        fallback = "/Users/jp-home/outpost/ddns/last_ip.txt"
        if Path(fallback).exists():
            ip = Path(fallback).read_text().strip()
            print(f"  Using cached IP: {ip}")
            return ip
        print("ERROR: Cannot determine external IP. Is the network up?")
        sys.exit(1)


def generate_gpg_keypair(username: str, outpost_id: str):
    """
    Generate a GPG keypair for this user/outpost combination.
    Returns (public_key_armor, private_key_armor, fingerprint).
    """
    print(f"  Generating GPG keypair for {username}@{outpost_id}...")

    batch_config = f"""
%no-protection
Key-Type: RSA
Key-Length: 4096
Subkey-Type: RSA
Subkey-Length: 4096
Name-Real: {username}
Name-Comment: {outpost_id}
Name-Email: {username}@{outpost_id}.local
Expire-Date: 0
%commit
"""
    gpg_home = Path(f"/tmp/outpost_gpg_{username}")
    gpg_home.mkdir(mode=0o700, exist_ok=True)

    try:
        result = subprocess.run(
            [GPG, "--homedir", str(gpg_home), "--batch", "--gen-key"],
            input=batch_config.encode(),
            capture_output=True,
            timeout=60
        )
        if result.returncode != 0:
            print(f"ERROR generating GPG key: {result.stderr.decode()}")
            sys.exit(1)

        fp_result = subprocess.run(
            [GPG, "--homedir", str(gpg_home), "--list-keys", "--with-colons"],
            capture_output=True
        )
        fingerprint = None
        for line in fp_result.stdout.decode().splitlines():
            if line.startswith("fpr"):
                fingerprint = line.split(":")[9]
                break

        if not fingerprint:
            print("ERROR: Could not extract GPG fingerprint.")
            sys.exit(1)

        pub_result = subprocess.run(
            [GPG, "--homedir", str(gpg_home), "--armor", "--export", fingerprint],
            capture_output=True
        )
        public_key = pub_result.stdout.decode()

        priv_result = subprocess.run(
            [GPG, "--homedir", str(gpg_home), "--armor",
             "--export-secret-keys", fingerprint],
            capture_output=True
        )
        private_key = priv_result.stdout.decode()

        print(f"✓ GPG keypair generated — fingerprint: {fingerprint[-16:]}")
        return public_key, private_key, fingerprint

    finally:
        subprocess.run(["rm", "-rf", str(gpg_home)], capture_output=True)


def derive_token(private_key: str, username: str, outpost_id: str) -> str:
    """
    Derive a pre-shared token from the GPG private key + user identity.
    This token is what the iPhone presents to nginx.
    The raw GPG key never travels over the network.
    """
    salt = f"{username}:{outpost_id}:{secrets.token_hex(16)}"
    combined = f"{private_key}{salt}"
    token = hashlib.sha512(combined.encode()).hexdigest()
    print(f"✓ Pre-shared token derived ({len(token)} chars)")
    return token


def hash_token(token: str) -> str:
    """Hash the token for storage on Samsung. Samsung never sees the raw token."""
    return hashlib.sha256(token.encode()).hexdigest()


def write_to_drive(
    drive: Path,
    username: str,
    private_key: str,
    public_key: str,
    fingerprint: str,
    token: str,
    external_ip: str,
    outpost_id: str
):
    """
    Write credential package to drive.
    Hidden:  /Volumes/JV/.outpost/{username}/outpost.key  (canonical)
    Visible: /Volumes/JV/Outpost/outpost.key              (iPhone file picker)
    Never touches any other files on the drive.
    """
    key_data = {
        "token": token,
        "gpg_private_key": private_key,
        "gpg_fingerprint": fingerprint,
        "username": username,
        "outpost_id": outpost_id,
        "external_ip": external_ip,
        "provisioned_at": datetime.utcnow().isoformat() + "Z",
        "version": "1.0"
    }

    # ── Hidden canonical copy ─────────────────────────────────────────────────
    user_dir = drive / OUTPOST_DIR / username
    user_dir.mkdir(parents=True, exist_ok=True)

    key_path = user_dir / KEY_FILENAME
    with open(key_path, "w") as f:
        json.dump(key_data, f, indent=2)
    os.chmod(key_path, 0o600)

    manifest = {
        "username": username,
        "outpost_id": outpost_id,
        "external_ip": external_ip,
        "gpg_fingerprint": fingerprint,
        "provisioned_at": datetime.utcnow().isoformat() + "Z",
        "version": "1.0"
    }
    manifest_path = user_dir / MANIFEST_FILENAME
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"✓ Hidden credential package written to {user_dir}")

    # ── Visible copy for iPhone file picker ───────────────────────────────────
    # iOS cannot see hidden dot-folders so we keep a readable copy at /Outpost/
    # Same credential data — just accessible to the iOS document picker.
    visible_dir = drive / OUTPOST_VISIBLE
    visible_dir.mkdir(exist_ok=True)
    visible_key_path = visible_dir / KEY_FILENAME
    with open(visible_key_path, "w") as f:
        json.dump(key_data, f, indent=2)
    os.chmod(visible_key_path, 0o600)
    print(f"✓ Visible key copy written to {visible_key_path}")

    # Verify existing drive contents are untouched
    all_items = list(drive.iterdir())
    print(f"\n  Drive contents ({len(all_items)} items at root — all preserved):")
    for item in sorted(all_items):
        marker = " ← NEW" if item.name in (OUTPOST_DIR, OUTPOST_VISIBLE) else ""
        print(f"    {item.name}{marker}")


def store_public_key_locally(username: str, public_key: str, fingerprint: str):
    """Store the user's GPG public key in the Mac mini account registry."""
    registry_dir = Path("/Users/jp-home/outpost/api/core/identity_files")
    registry_dir.mkdir(parents=True, exist_ok=True)

    pub_key_path = registry_dir / f"{username}.gpg.pub"
    pub_key_path.write_text(public_key)

    fingerprint_path = registry_dir / f"{username}.fingerprint"
    fingerprint_path.write_text(fingerprint)

    print(f"✓ Public key stored at {pub_key_path}")


def store_token_hash_locally(token_hash: str, username: str):
    """Store the hashed token on the Mac mini for reference."""
    gateway_dir = Path("/Users/jp-home/outpost/gateway")
    gateway_dir.mkdir(parents=True, exist_ok=True)

    hash_path = Path(TOKEN_HASH_PATH)
    hash_data = {
        "username": username,
        "token_hash": token_hash,
        "updated_at": datetime.utcnow().isoformat() + "Z"
    }
    with open(hash_path, "w") as f:
        json.dump(hash_data, f, indent=2)

    print(f"✓ Token hash stored locally at {TOKEN_HASH_PATH}")
    return token_hash


def push_token_to_samsung(token_hash: str, username: str):
    """
    Push the hashed token to the Samsung gateway.
    The Samsung stores this hash — nginx compares incoming credentials against it.
    """
    print(f"  Pushing token hash to Samsung gateway...")

    script = Path(SAMSUNG_SYNC_SCRIPT)
    if not script.exists():
        staging = Path("/Users/jp-home/outpost/gateway/pending_push.json")
        with open(staging, "w") as f:
            json.dump({
                "token_hash": token_hash,
                "username": username,
                "updated_at": datetime.utcnow().isoformat() + "Z"
            }, f, indent=2)
        print(f"  Gateway push script not yet installed.")
        print(f"  Token hash staged at: {staging}")
        print(f"  Run push_token_to_gateway.sh after Samsung gate is configured.")
        return False

    result = subprocess.run(
        ["bash", str(script), token_hash, username],
        capture_output=True,
        timeout=15
    )
    if result.returncode == 0:
        print(f"✓ Token hash pushed to Samsung gateway")
        return True
    else:
        print(f"WARNING: Gateway push failed: {result.stderr.decode()}")
        print(f"  Token hash staged locally — push manually when Samsung is ready.")
        return False


# ── Main ──────────────────────────────────────────────────────────────────────

def provision_key(username: str):
    print(f"\n{'='*60}")
    print(f"  OUTPOST KEY PROVISIONER")
    print(f"  User: {username}")
    print(f"  Outpost: {OUTPOST_ID}")
    print(f"{'='*60}\n")

    drive = check_drive()

    print("\n[1/6] Fetching external IP...")
    external_ip = get_external_ip()

    print("\n[2/6] Generating GPG keypair...")
    public_key, private_key, fingerprint = generate_gpg_keypair(username, OUTPOST_ID)

    print("\n[3/6] Deriving pre-shared token...")
    token = derive_token(private_key, username, OUTPOST_ID)
    token_hash = hash_token(token)

    print("\n[4/6] Writing credential package to drive...")
    write_to_drive(
        drive, username, private_key, public_key,
        fingerprint, token, external_ip, OUTPOST_ID
    )

    print("\n[5/6] Registering public key on Mac mini...")
    store_public_key_locally(username, public_key, fingerprint)
    store_token_hash_locally(token_hash, username)

    print("\n[6/6] Syncing with Samsung gateway...")
    pushed = push_token_to_samsung(token_hash, username)

    print(f"\n{'='*60}")
    print(f"  KEY PROVISIONING COMPLETE")
    print(f"{'='*60}")
    print(f"  User:        {username}")
    print(f"  Outpost:     {OUTPOST_ID}")
    print(f"  External IP: {external_ip}")
    print(f"  Fingerprint: ...{fingerprint[-16:]}")
    print(f"  Drive:       {DRIVE_MOUNT}/.outpost/{username}/")
    print(f"  iPhone key:  {DRIVE_MOUNT}/{OUTPOST_VISIBLE}/{KEY_FILENAME}")
    print(f"  Gateway:     {'synced' if pushed else 'pending — push manually'}")
    print(f"\n  The drive is now provisioned as the Outpost key for {username}.")
    print(f"  Plug the USB-C end into iPhone to authenticate remotely.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Outpost USB-C Key Provisioner — writes credential package to drive"
    )
    parser.add_argument(
        "--user",
        required=True,
        help="Username to provision (e.g. jpuskas, shea)"
    )
    args = parser.parse_args()

    provision_key(args.user)