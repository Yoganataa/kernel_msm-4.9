#!/usr/bin/env python3
"""Wire BakaSU manual hooks into the Mi8937 4.9 kernel tree.

The Mi-Thorium tree carries backslashxx-style call sites guarded by
CONFIG_KSU_STATIC_HOOKS. BakaSU v4.2 keeps the same handlers under
CONFIG_KSU_MANUAL_HOOK, but it rejects the vfs_read hook and needs the
fstat return hooks plus the reboot hook. Every edit asserts its anchor,
so a drifted tree fails here instead of building a kernel without root.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()


def read(rel: str) -> str:
    return (ROOT / rel).read_text()


def write(rel: str, text: str) -> None:
    (ROOT / rel).write_text(text)


def replace_once(rel: str, old: str, new: str) -> None:
    text = read(rel)
    count = text.count(old)
    if count != 1:
        sys.exit(f"{rel}: expected one match for {old.splitlines()[0]!r}, found {count}")
    write(rel, text.replace(old, new, 1))


def replace_all(rel: str, old: str, new: str, minimum: int = 1) -> None:
    text = read(rel)
    count = text.count(old)
    if count < minimum:
        sys.exit(f"{rel}: expected at least {minimum} matches for {old.splitlines()[0]!r}, found {count}")
    write(rel, text.replace(old, new))


def switch_guard(rel: str, minimum: int = 2) -> None:
    replace_all(
        rel,
        "IS_ENABLED(CONFIG_KSU_STATIC_HOOKS)",
        "IS_ENABLED(CONFIG_KSU_MANUAL_HOOK)",
        minimum,
    )


# fs/stat.c: reuse the existing vfs_fstatat hook and add the return hooks.
switch_guard("fs/stat.c")
replace_once(
    "fs/stat.c",
    "#if !defined(__ARCH_WANT_STAT64) || defined(__ARCH_WANT_SYS_NEWFSTATAT)\n",
    """\
#ifdef CONFIG_KSU_MANUAL_HOOK
extern void ksu_handle_newfstat_ret(unsigned int *fd, struct stat __user **statbuf_ptr);
#if defined(__ARCH_WANT_STAT64) || defined(__ARCH_WANT_COMPAT_STAT64)
extern void ksu_handle_fstat64_ret(unsigned long *fd, struct stat64 __user **statbuf_ptr);
#endif
#endif

#if !defined(__ARCH_WANT_STAT64) || defined(__ARCH_WANT_SYS_NEWFSTATAT)
""",
)
replace_once(
    "fs/stat.c",
    """\
SYSCALL_DEFINE2(newfstat, unsigned int, fd, struct stat __user *, statbuf)
{
	struct kstat stat;
	int error = vfs_fstat(fd, &stat);

	if (!error)
		error = cp_new_stat(&stat, statbuf);

	return error;
}""",
    """\
SYSCALL_DEFINE2(newfstat, unsigned int, fd, struct stat __user *, statbuf)
{
	struct kstat stat;
	int error = vfs_fstat(fd, &stat);

	if (!error)
		error = cp_new_stat(&stat, statbuf);

#ifdef CONFIG_KSU_MANUAL_HOOK
	ksu_handle_newfstat_ret(&fd, &statbuf);
#endif
	return error;
}""",
)
replace_once(
    "fs/stat.c",
    """\
SYSCALL_DEFINE2(fstat64, unsigned long, fd, struct stat64 __user *, statbuf)
{
	struct kstat stat;
	int error = vfs_fstat(fd, &stat);

	if (!error)
		error = cp_new_stat64(&stat, statbuf);

	return error;
}""",
    """\
SYSCALL_DEFINE2(fstat64, unsigned long, fd, struct stat64 __user *, statbuf)
{
	struct kstat stat;
	int error = vfs_fstat(fd, &stat);

	if (!error)
		error = cp_new_stat64(&stat, statbuf);

#ifdef CONFIG_KSU_MANUAL_HOOK
	ksu_handle_fstat64_ret(&fd, &statbuf);
#endif
	return error;
}""",
)

# fs/open.c: reuse the existing faccessat call site.
switch_guard("fs/open.c")

# fs/read_write.c: BakaSU rejects ksu_vfs_read_hook; its init rc hook uses LSM.
replace_once(
    "fs/read_write.c",
    """\
#if IS_ENABLED(CONFIG_KSU_STATIC_HOOKS)
extern bool ksu_vfs_read_hook __read_mostly;
extern int ksu_handle_vfs_read(struct file **file_ptr, char __user **buf_ptr,
			size_t *count_ptr, loff_t **pos);
#endif
""",
    "",
)
replace_once(
    "fs/read_write.c",
    """\
#if IS_ENABLED(CONFIG_KSU_STATIC_HOOKS)
	if (unlikely(ksu_vfs_read_hook))
		ksu_handle_vfs_read(&file, &buf, &count, &pos);
#endif
""",
    "",
)

# fs/exec.c: replace the old dual entry point with the BakaSU pair.
replace_once(
    "fs/exec.c",
    """\
#if IS_ENABLED(CONFIG_KSU_STATIC_HOOKS)
extern bool ksu_execveat_hook __read_mostly;
extern int ksu_handle_execveat(int *fd, struct filename **filename_ptr, void *argv,
			void *envp, int *flags);
extern int ksu_handle_execveat_sucompat(int *fd, struct filename **filename_ptr,
				 void *argv, void *envp, int *flags);
#endif
""",
    """\
#ifdef CONFIG_KSU_MANUAL_HOOK
extern int ksu_handle_execveat(int *fd, struct filename **filename_ptr, void *argv,
			void *envp, int *flags);
extern int ksu_handle_post_execveat(int *fd, struct filename **filename_ptr, void *argv,
			void *envp, int *flags, int *retval);
#endif
""",
)
replace_once(
    "fs/exec.c",
    """\
#if IS_ENABLED(CONFIG_KSU_STATIC_HOOKS)
	if (unlikely(ksu_execveat_hook))
		ksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);
	else
		ksu_handle_execveat_sucompat(&fd, &filename, &argv, &envp, &flags);
#endif
""",
    """\
#ifdef CONFIG_KSU_MANUAL_HOOK
	ksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);
#endif
""",
)
replace_once(
    "fs/exec.c",
    """\
out_ret:
	putname(filename);
	return retval;
}""",
    """\
out_ret:
#ifdef CONFIG_KSU_MANUAL_HOOK
	ksu_handle_post_execveat(&fd, &filename, &argv, &envp, &flags, &retval);
#endif
	putname(filename);
	return retval;
}""",
)

# kernel/reboot.c: BakaSU's supercall entry point.
replace_once(
    "kernel/reboot.c",
    """\
SYSCALL_DEFINE4(reboot, int, magic1, int, magic2, unsigned int, cmd,
""",
    """\
#ifdef CONFIG_KSU_MANUAL_HOOK
extern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd, void __user **arg);
#endif

SYSCALL_DEFINE4(reboot, int, magic1, int, magic2, unsigned int, cmd,
""",
)
replace_once(
    "kernel/reboot.c",
    """\
	char buffer[256];
	int ret = 0;

	/* We only trust the superuser with rebooting the system. */
""",
    """\
	char buffer[256];
	int ret = 0;

#ifdef CONFIG_KSU_MANUAL_HOOK
	ksu_handle_sys_reboot(magic1, magic2, cmd, &arg);
#endif

	/* We only trust the superuser with rebooting the system. */
""",
)

checks = {
    "fs/stat.c": ["ksu_handle_stat", "ksu_handle_newfstat_ret", "ksu_handle_fstat64_ret"],
    "fs/open.c": ["ksu_handle_faccessat"],
    "fs/exec.c": ["ksu_handle_execveat", "ksu_handle_post_execveat"],
    "kernel/reboot.c": ["ksu_handle_sys_reboot"],
}
for rel, needles in checks.items():
    body = read(rel)
    for needle in needles:
        if needle not in body:
            sys.exit(f"{rel}: {needle} missing after patching")

if "ksu_vfs_read_hook" in read("fs/read_write.c"):
    sys.exit("fs/read_write.c: ksu_vfs_read_hook survived")
if "ksu_execveat_hook" in read("fs/exec.c"):
    sys.exit("fs/exec.c: ksu_execveat_hook survived")

print("BakaSU manual hooks applied")
