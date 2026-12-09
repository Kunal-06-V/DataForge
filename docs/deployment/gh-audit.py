"""Report questionable tracked paths and credential signatures without printing values."""
import re
import subprocess
from pathlib import Path

patterns = {
    "private key": rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    "GitHub token": rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "AWS access key": rb"(?:AKIA|ASIA)[A-Z0-9]{16}",
    "embedded DSN credentials": rb"(?:postgres(?:ql)?(?:\+psycopg)?|rediss?)://[^\s:/@]+:([^\s@]+)@",
}
sample_values = {b"YOUR_PASSWORD", b"local-ci-only"}
secret_names = {"DATABASE_URL", "REDIS_URL", "POSTGRES_PASSWORD", "JWT_SECRET",
                "CREDENTIAL_SECRET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}
local_values = set()
if Path(".env").exists():
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name in secret_names and len(value) >= 12:
            local_values.add(value.encode())
        if name in {"DATABASE_URL", "REDIS_URL"}:
            password = re.search(patterns["embedded DSN credentials"], value.encode())
            if password and len(password.group(1)) >= 12:
                local_values.add(password.group(1))
import os
rotated = os.environ.get("DATAFORGE_ROTATED_LOCAL_PASSWORD", "")
if len(rotated) >= 12:
    local_values.add(rotated.encode())

def git(*arguments):
    return subprocess.check_output(["git", *arguments])

def inspect(path, content):
    if not re.search(r"(?:^|/)(?:\.env(?!\.example$)[^/]*|var/|node_modules/|dist/|__pycache__/)|\.(?:sqlite[^/]*|log|pem|key)$", path):
        for label, regex in patterns.items():
            for match in re.finditer(regex, content):
                if label != "embedded DSN credentials" or match.group(1) not in sample_values:
                    print(f"{path}: {label}")
                    return False
        if any(value in content for value in local_values):
            print(f"{path}: known local credential")
            return False
        return True
    print(f"{path}: excluded file type")
    return False

clean = True
objects = set()
for commit in git("rev-list", "--all").decode().splitlines():
    for entry in git("ls-tree", "-rz", commit).split(b"\0"):
        if entry:
            descriptor, path = entry.split(b"\t", 1)
            kind, oid = descriptor.split()[1:]
            if kind == b"blob":
                objects.add((path.decode(), oid.decode()))
for path, oid in sorted(objects):
    clean = inspect(path, git("cat-file", "blob", oid)) and clean
for entry in git("ls-files", "-sz").split(b"\0"):
    if entry:
        descriptor, path = entry.split(b"\t", 1)
        oid = descriptor.split()[1].decode()
        record = (path.decode(), oid)
        if record not in objects:
            clean = inspect(record[0], git("cat-file", "blob", oid)) and clean
print("Git credential scan passed" if clean else "Git credential scan found possible matches")
raise SystemExit(0 if clean else 1)
