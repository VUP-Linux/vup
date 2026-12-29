# VUP Patches to void-packages

This document tracks modifications made to the upstream void-packages (xbps-src) codebase.

## Upstream snapshot

`vup/common/`, `vup/etc/`, and `vup/xbps-src` were last refreshed from
void-linux/void-packages commit `77bf0c2844dfdcd425eb56387e7b90f6206a294d`
on 2026-07-27. The VUP-specific changes documented below were then reapplied.

## common/shlibs - VUP shlibs during builds

**File:** `vup/common/shlibs`

`vup/common/shlibs` was refreshed from void-linux/void-packages commit
`db8e613b3d9e6792288eadb771a38de740f16153` on 2026-12-29 and extended with
the Hyprland ecosystem SONAMEs (`aquamarine`, `hyprcursor`, `hyprgraphics`,
`hyprlang`, `hyprutils`, `hyprwire`).

`pr-check.yml` and `build.yml` copy this file over `void-packages/common/shlibs`
during xbps-src setup, so package builds use VUP's shlib mapping instead of the
upstream snapshot. Upstream `common/shlibs` tracks Void's current packages and
can fall behind VUP's new library packages; keeping this file synced with
upstream plus VUP's additions avoids SONAME bump / unknown shlib failures.

## common.sh - Category-aware template resolution

**File:** `vup/common/xbps-src/shutils/common.sh`

VUP uses a categorized `srcpkgs/` structure:
```
srcpkgs/<category>/<pkgname>/template
```

Instead of the flat upstream structure:
```
srcpkgs/<pkgname>/template
```

### Changes in `setup_pkg()`:

1. **Early Template Resolution**: Moved template path resolution logic to run *before* sourcing environment setup scripts. This ensures `git.sh` has access to the correct path.

2. **Category-aware path lookup**: Added logic to search `srcpkgs/*/<pkg>/template` if flat path is missing.

3. **Variables Export**:
   - `_srcpkg_dir`: Full path to the package directory.
   - `XBPS_PKG_CATEGORY`: The category name (if found).

4. **Updated Variables**: `FILESDIR` and `PATCHESDIR` now use `_srcpkg_dir` instead of hardcoded paths.

## git.sh - Use resolved package directory

**File:** `vup/common/environment/setup/git.sh`

- Updated `SOURCE_DATE_EPOCH` calculation to use `_srcpkg_dir` (if set) to correctly find template files in categorized structure.

## xbps-src - Category-aware triggers

**File:** `vup/xbps-src`

- Updated `XBPS_TRIGGERSDIR` definition to check `srcpkgs/core/xbps-triggers/files` before falling back to flat path, enabling triggers to be found in the categorized structure.
