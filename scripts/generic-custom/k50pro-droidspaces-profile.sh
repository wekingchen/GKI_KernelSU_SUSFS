#!/usr/bin/env bash
# K50 Pro dedicated profile; artifacts released only after paired ABI gate.
set -euo pipefail
[[ $# == 3 ]] || { echo "usage: $0 prepare|verify KERNEL_ROOT DEFCONFIG" >&2; exit 2; }
phase="$1"; root="$2"; defconfig="$3"
here="$(cd "$(dirname "$0")" && pwd)"
mode="${K50PRO_PROFILE:?K50 Pro profile required}"
evidence="${GITHUB_WORKSPACE:?}/k50pro-droidspaces-evidence"
mkdir -p "$evidence"
case "$mode" in
  baseline-layout-probe) flags=() ;;
  joint-probe) flags=(MACVLAN CGROUP_NET_PRIO CFS_BANDWIDTH) ;;
  *) echo "Unknown K50 Pro profile: $mode" >&2; exit 2 ;;
esac
case "$phase" in
  prepare)
    [[ -f "$defconfig" && -x "$root/common/scripts/config" ]]
    # NoMount is built in on this profile. Keep its module-only declaration
    # under the same preprocessor guard as its existing uses.
    if grep -qx 'CONFIG_NOMOUNT=y' "$defconfig"; then
      nm="$root/common/fs/nomount/nomount.c"
      [[ -f "$nm" ]] || { echo "::error::NoMount source missing" >&2; exit 1; }
      python3 "$here/k50pro-nomount-compat.py" "$nm" | tee "$evidence/nomount-compat.txt"
      git -C "$root/common/NoMount" rev-parse HEAD > "$evidence/NoMount.commit"
      git -C "$root/common/NoMount" diff --check
      git -C "$root/common/NoMount" diff -- kernel/src/nomount.c > "$evidence/nomount-compat.patch"
    fi
    printf '%s\n' "$mode" > "$evidence/mode.txt"
    git -C "$root/common" rev-parse HEAD > "$evidence/source-commit.txt"
    git -C "$root/common" diff --stat > "$evidence/source-diff-stat.txt"
    git -C "$root/common" diff --binary HEAD | sha256sum | cut -d" " -f1 > "$evidence/tracked-source-diff.sha256"
    git -C "$root/common" status --porcelain=v1 --untracked-files=all > "$evidence/source-status.txt"
    if [[ -d "$root/.repo" ]]; then
      (cd "$root" && repo manifest -r) > "$evidence/repo-manifest.xml" || { echo "::error::repo manifest capture failed"; exit 1; }
    fi
    for component in KernelSU AnyKernel3; do
      if [[ -e "$root/$component/.git" ]]; then
        git -C "$root/$component" rev-parse HEAD > "$evidence/$component.commit"
      fi
    done
    # Capture the exact patched source used by the builder for controller/KMI analysis.
    audit="$evidence/controller-source"
    for path in include/linux/cgroup_subsys.h include/linux/cgroup-defs.h include/linux/sched.h kernel/cgroup/pids.c kernel/cgroup/cgroup.c kernel/cgroup/Makefile net/core/Makefile net/core/netprio_cgroup.c kernel/sched/sched.h kernel/sched/fair.c init/Kconfig drivers/net/Kconfig; do
      if [[ -f "$root/common/$path" ]]; then
        mkdir -p "$audit/$(dirname "$path")"
        cp "$root/common/$path" "$audit/$path"
      fi
    done
    {
      for path in include/linux/cgroup_subsys.h kernel/cgroup/pids.c kernel/cgroup/cgroup.c kernel/cgroup/Makefile net/core/Makefile kernel/sched/sched.h kernel/sched/fair.c init/Kconfig; do
        if [[ -f "$root/common/$path" ]]; then
          echo "=== $path ==="
          grep -nE 'pids_cgrp_id|pids_cgrp_subsys|net_prio_cgrp_id|net_prio_cgrp_subsys|SUBSYS\((pids|net_prio|net_cls)\)|CONFIG_CGROUP_(PIDS|NET_PRIO)|CONFIG_CFS_BANDWIDTH|cgroup_subsys_name\[|RCU_INIT_POINTER\(init_task.cgroups' "$root/common/$path" || true
        fi
      done
    } > "$evidence/controller-source-summary.txt"
    cat "$evidence/controller-source-summary.txt"
    cp "$defconfig" "$evidence/before.defconfig"
    for flag in "${flags[@]}"; do
      "$root/common/scripts/config" --file "$defconfig" --enable "$flag"
    done
    if [[ "$mode" == joint-probe ]]; then
      "$root/common/scripts/config" --file "$defconfig" --disable CGROUP_PIDS
      python3 "$here/k50pro-droidspaces-pids-slot.py" "$root/common"
      git -C "$root/common" diff --check -- kernel/cgroup/pids.c kernel/cgroup/Makefile net/core/Makefile kernel/cgroup/cgroup.c
      git -C "$root/common" diff -- kernel/cgroup/pids.c kernel/cgroup/Makefile net/core/Makefile kernel/cgroup/cgroup.c > "$evidence/pids-slot-source.diff"
    fi
    if [[ "$mode" == joint-probe ]]; then
      python3 "$here/k50pro-droidspaces-cfs-sidecar.py" "$root/common"
      git -C "$root/common" diff --check -- kernel/sched
      git -C "$root/common" diff -- kernel/sched > "$evidence/cfs-sidecar-source.diff"
    fi
    cp "$defconfig" "$evidence/requested.defconfig"
    ;;
  verify)
    # Android 12 build/build.sh outputs the actual Kconfig here, not stock_defconfig.
    out="$root/out/android12-5.10"
    cfg="$out/common/.config"
    [[ -s "$cfg" ]] || { echo "::error::Actual build .config missing: $cfg"; exit 1; }
    cp "$cfg" "$evidence/final.config"
    for candidate in "$out/common/Module.symvers" "$out/dist/Module.symvers"; do
      if [[ -s "$candidate" ]]; then cp "$candidate" "$evidence/Module.symvers"; break; fi
    done
    [[ -s "$evidence/Module.symvers" ]] || { echo "::error::Module.symvers missing"; exit 1; }
    grep -qx "CONFIG_MODVERSIONS=y" "$cfg" || { echo "::error::MODVERSIONS disabled; CRC evidence invalid"; exit 1; }
    for flag in "${flags[@]}"; do
      grep -qx "CONFIG_${flag}=y" "$cfg" || { echo "::error::CONFIG_${flag} did not resolve to y"; exit 1; }
    done
    if [[ "$mode" == joint-probe ]]; then
      grep -qx '# CONFIG_CGROUP_PIDS is not set' "$cfg" || { echo "::error::PIDs enum slot unexpectedly enabled"; exit 1; }
      grep -qx 'CONFIG_CGROUP_NET_PRIO=y' "$cfg"
      grep -qF 'struct cgroup_subsys net_prio_cgrp_subsys' "$root/common/kernel/cgroup/pids.c"
      grep -qF 'cgroup_subsys_name[net_prio_cgrp_id] = "pids";' "$root/common/kernel/cgroup/cgroup.c"
    fi
    grep -E '^(CONFIG_(MACVLAN|CGROUP_PIDS|CFS_BANDWIDTH|FAIR_GROUP_SCHED|CGROUP_SCHED|CGROUP_NET_PRIO|CGROUP_NET_CLASSID)=|# CONFIG_(MACVLAN|CGROUP_PIDS|CFS_BANDWIDTH|FAIR_GROUP_SCHED|CGROUP_SCHED|CGROUP_NET_PRIO|CGROUP_NET_CLASSID) is not set)' "$cfg" | tee "$evidence/controller-config.txt"
    if [[ "$mode" == joint-probe ]]; then
      grep -qx "CONFIG_ANDROID_KABI_RESERVE=y" "$cfg" || { echo "::error::Existing KABI reserve not enabled"; exit 1; }
    fi
    if [[ "$mode" == baseline-layout-probe || "$mode" == joint-probe ]]; then
      command -v pahole >/dev/null
      [[ -s "$out/common/vmlinux" ]]
      for type in task_group cfs_rq rq task_struct sched_entity cgroup_subsys_state css_set; do
        pahole -C "$type" "$out/common/vmlinux" > "$evidence/layout-$type.txt"
        grep -Eq 'size:[[:space:]]*[0-9]+' "$evidence/layout-$type.txt" || { echo "::error::Missing layout for $type"; exit 1; }
      done
      echo "K50PRO_LAYOUT_CAPTURE=COMPLETE"
    fi
    if [[ "$mode" == joint-probe ]]; then
      # Raw kernel only. Never package a generic boot or flashable AnyKernel here.
      mkdir -p "$evidence/raw-kernel"
      for image in Image Image.lz4; do
        [[ -s "$out/dist/$image" ]] || { echo "::error::Missing candidate $image"; exit 1; }
        cp "$out/dist/$image" "$evidence/raw-kernel/$image"
      done
      gzip -n -c "$evidence/raw-kernel/Image" > "$evidence/raw-kernel/Image.gz"
      cp "$out/common/include/config/kernel.release" "$evidence/raw-kernel/kernel.release"
      python3 "$here/k50pro-verify-test-kernel.py" "$evidence/raw-kernel" --record
      [[ -f "$GITHUB_WORKSPACE/AnyKernel3/anykernel.sh" ]]
      cp -a "$GITHUB_WORKSPACE/AnyKernel3" "$evidence/ak3-template"
    fi
    sha256sum "$evidence/final.config" "$evidence/Module.symvers" > "$evidence/sha256.txt"
    ;;
  *) exit 2 ;;
esac
