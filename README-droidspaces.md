# droidspaces-4.9 — rolex kernel, BakaSU, Droidspaces

This is the default branch so DeepWiki indexes the exact tree used for the
Redmi 4A (`rolex`) kernel work.

It is based on `Mi-Thorium/kernel_msm-4.9` at
`1be17e85c390a9e20a15e410837b151b5f1bcd3d`, the commit the installed
LineageOS 18.1 ROM reports as `4.9.337-Mi8937v2-g1be17e85c390`.
No kernel source is changed on this branch: the CI run adds BakaSU, the
manual hooks, and one patch to the pinned Prima WLAN driver before
compiling.

## Build

Dispatch **build-kernel** (`.github/workflows/build-kernel.yml`) from the
Actions tab. It runs on `ubuntu-22.04` and:

1. Clones the manifest-linked trees that the kernel source expects but does
   not contain: the Xiaomi devicetrees, the techpacks, and the Prima WLAN
   driver. Each is pinned to its December 2024 commit, because those branches
   moved after the ROM was built. It then applies
   `.github/patches/prima-mgmt-tx-null-chan.patch` to Prima: cfg80211 may
   pass a NULL channel to `mgmt_tx`, and the pinned revision dereferences it.
2. Installs AOSP clang `r416183b1` (12.0.7) from a GitHub mirror and uses
   the distro `aarch64-linux-gnu` binutils, the usual combination for a 4.9
   Android kernel.
3. Runs BakaSU's `kernel/setup.sh` at `v4.2.0-rc3`, then
   `scripts/bakasu_hooks.py` to wire the manual hooks.
4. Merges `vendor/msm8937-perf_defconfig` with the Xiaomi fragments and
   `droidspaces.config`, asserts the resulting options and the release
   string, then builds `dtbs` and `Image.gz-dtb`.
5. Packages the image with AnyKernel3 and uploads the zip plus `sha256.txt`.

The output is **not** a boot image: flash the zip from recovery. The ROM does
not enable AVB, so no vbmeta handling is needed.

## ABI of the result

The vendor modules in `/vendor/lib/modules` come from the ROM build and may
still be requested by `modprobe`. Two things keep them loadable:

- `.scmversion` pins the local version to `-g1be17e85c390`, so the release
  string (and therefore the module vermagic) is exactly the ROM's
  `4.9.337-Mi8937v2-g1be17e85c390`.
- `CONFIG_MODULE_SIG` is off: the ROM's private signing key is not
  available, so the kernel ignores the signatures the ROM appended instead
  of rejecting the modules.
- `CONFIG_MODVERSIONS` stays on: the vermagic string itself contains
  `modversions`, so turning it off would make every ROM module fail the
  vermagic check. A module whose symbol CRC moved will still fail to load,
  but the four vendor modules are optional and none of them load at boot.

This is a personal development kernel. It is not a general-purpose release.

## Files

| Path | Purpose |
|---|---|
| `.github/workflows/build-kernel.yml` | The manual build, with every dependency pinned |
| `.github/patches/prima-mgmt-tx-null-chan.patch` | NULL-channel guard for the pinned Prima `mgmt_tx` |
| `droidspaces.config` | BakaSU manual-hook options, Droidspaces options, ABI pins |
| `scripts/bakasu_hooks.py` | Rewires the in-tree static hook call sites to BakaSU's manual hooks |
| `README-droidspaces.md` | This file |

The kernel tree already carries static hook call sites guarded by
`CONFIG_KSU_STATIC_HOOKS`; BakaSU rejects the `vfs_read` one and needs the
fstat return hooks and the reboot hook. `scripts/bakasu_hooks.py` asserts
every anchor, so a drifted tree stops the build with a readable error rather
than compiling a kernel without root.
