#!/usr/bin/env python3
"""Portable paths, private directories and filesystem-safe migration refs."""

import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


ACL_COMMON = """
$ErrorActionPreference = 'Stop'
$path = $env:CLEAN_CUT_PRIVATE_DIR
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
"""
ACL_PROTECT = ACL_COMMON + """
$acl = Get-Acl -LiteralPath $path
$acl.SetAccessRuleProtection($true, $false)
foreach ($rule in @($acl.Access)) { $acl.RemoveAccessRuleSpecific($rule) }
foreach ($identity in @($sid, [System.Security.Principal.SecurityIdentifier]'S-1-5-18')) {
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
}
[System.IO.Directory]::SetAccessControl($path, $acl)
"""
ACL_CHECK = ACL_COMMON + """
$acl = Get-Acl -LiteralPath $path
$allowed = @($sid.Value, 'S-1-5-18', 'S-1-5-32-544')
$rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
if ($rules.Count -eq 0) { throw 'Directory has no verifiable access rules' }
foreach ($rule in $rules) {
    if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $allowed) {
        throw 'Directory grants access beyond the current user, SYSTEM and Administrators'
    }
}
"""


def windows_acl(path, protect=False):
    executable = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    subprocess.run(
        [str(executable), "-NoProfile", "-NonInteractive", "-Command",
         ACL_PROTECT if protect else ACL_CHECK],
        env={**os.environ, "CLEAN_CUT_PRIVATE_DIR": str(path.resolve())},
        check=True,
    )


def protect_directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"not an ordinary directory: {path}")
    if os.name == "nt":
        windows_acl(path, protect=True)
    else:
        path.chmod(0o700)


def check_private_directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"not an ordinary directory: {path}")
    if os.name == "nt":
        windows_acl(path)
    else:
        info = path.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError(f"directory must be owned by the operator with mode 0700: {path}")


def check_windows_refs(refs):
    seen = set()
    directories = {}
    reserved = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.IGNORECASE)
    for ref in refs:
        for component in ref.split("/"):
            if (not component or component.endswith((".", " ")) or reserved.match(component)
                    or re.search(r'[<>:"\\|?*\x00-\x1f]', component)):
                raise ValueError(f"ref cannot be stored safely on Windows: {ref}")
        folded = ref.casefold()
        if folded in seen:
            raise ValueError(f"case-insensitive ref collision on Windows: {ref}")
        seen.add(folded)
        parts = ref.split("/")
        for i in range(1, len(parts)):
            directory = "/".join(parts[:i])
            if directories.setdefault(directory.casefold(), directory) != directory:
                raise ValueError(f"inconsistent ref directory spelling on Windows: {directory}")
    for ref in seen:
        parts = ref.split("/")
        if any("/".join(parts[:i]) in seen for i in range(1, len(parts))):
            raise ValueError(f"case-insensitive ref directory collision on Windows: {ref}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    path_command = commands.add_parser("path")
    path_command.add_argument("value", type=Path)
    path_command.add_argument("base", type=Path, nargs="?", default=Path.cwd())
    for name in ("private-dir", "check-private-dir"):
        commands.add_parser(name).add_argument("directory", type=Path)
    commands.add_parser("temp-dir")
    commands.add_parser("check-refs").add_argument("refs", nargs="*")
    args = parser.parse_args()
    try:
        if args.command == "path":
            path = args.value if args.value.is_absolute() else args.base / args.value
            print(path.resolve().as_posix())
        elif args.command == "private-dir":
            args.directory.mkdir(mode=0o700)
            protect_directory(args.directory)
        elif args.command == "check-private-dir":
            check_private_directory(args.directory)
        elif args.command == "temp-dir":
            path = Path(tempfile.mkdtemp(prefix="clean-cut-"))
            try:
                protect_directory(path)
            except (OSError, ValueError, subprocess.CalledProcessError):
                path.rmdir()
                raise
            print(path.as_posix())
        elif args.command == "check-refs":
            refs = args.refs
            if not refs:
                import sys
                refs = [line.rstrip("\n").split("\t")[-1] for line in sys.stdin if line.strip()]
            if os.name == "nt":
                check_windows_refs(refs)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
