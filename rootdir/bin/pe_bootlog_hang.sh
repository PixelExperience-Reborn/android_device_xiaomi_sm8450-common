#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience-Reborn bring-up, userdebug and eng builds only
# (rootdir/etc/init/debug/pe_bootlog.rc): what a boot that hangs on the boot
# animation waits for, kept where the hang does not take it away.
#
# Not on /data: the first boot of a slot that has not booted successfully yet
# runs with a userdata checkpoint (vold NeedsCheckpoint, fstab checkpoint=fs;
# on f2fs /data is mounted with checkpoint=disable), and when that boot never
# completes everything it wrote to /data is rolled back, logs, dropbox and
# tombstones alike. /metadata has no checkpoint, recovery can read it and the
# build of the other slot does not touch these files:
#
#   /metadata/pe_bootlog/hang_<slot>/build.txt        fingerprint of the build
#   /metadata/pe_bootlog/hang_<slot>/hang-<t>s.tgz    snapshot <t> seconds
#                                                     after the kernel started
#
# A snapshot holds the Java and native stacks of system_server, the native
# stacks of surfaceflinger and of the stock vibrator HAL, the registered
# services, the processes with their wait channels, the kernel log, the state
# of the init services and logcat from logd: in the first snapshot all of it
# since the boot started, in the later ones the last lines. init stops this
# script with its service once the boot has completed; the next boot of the
# slot starts the directory afresh.

meta=/metadata/pe_bootlog/hang$(getprop ro.boot.slot_suffix)
stage=/dev/pe_bootlog_hang

rm -rf "$meta" "$stage"
mkdir -p "$meta" "$stage"
chmod 0770 "$meta"
# Of the system partition: ro.build.fingerprint is the stock one, the same for every build.
getprop ro.system.build.fingerprint > "$meta/build.txt"

# logd keeps 2 MiB a buffer (ro.logd.size): a boot that hangs for minutes
# overruns it. 16 MiB a buffer until the next reboot.
logcat -b main,system,crash,events -G 16M

free_kib() {
    df -k /metadata | awk 'NR == 2 { print $4 }'
}

# /metadata also holds the vold keys and the OTA snapshot state: a snapshot is
# kept only if at least 4 MiB of it stay free.
keep() {
    need=$(( $(stat -c %s "$1") / 1024 + 1 ))
    if [ $(( $(free_kib) - need )) -ge 4096 ]; then
        cp "$1" "$meta/$2.tmp" && mv "$meta/$2.tmp" "$meta/$2"
    fi
    rm -f "$1"
}

# $1: name of the snapshot; $2: logcat options limiting the lines, if any.
snapshot() {
    name="hang-$1"
    out="$stage/$name"
    mkdir -p "$out"
    # Only init service states and boot timings of the properties: the rest
    # can hold identifiers of the device or of its owner.
    getprop | grep -E '^\[(init\.svc\.|init\.svc_debug_pid\.|ro\.boottime\.|sys\.boot_completed|dev\.bootcomplete|service\.bootanim)' \
        > "$out/props.txt"
    timeout 30 service list > "$out/services.txt" 2>&1
    ps -A -o PID,PPID,S,WCHAN,CMD > "$out/ps.txt" 2>&1
    dmesg > "$out/dmesg.txt" 2>&1
    for proc in system_server surfaceflinger vendor.xiaomi.hardware.vibratorfeature.service; do
        for pid in $(pidof "$proc"); do
            if [ "$proc" = system_server ]; then
                timeout 60 debuggerd -j "$pid" > "$out/$proc-$pid-java.txt" 2>&1
            fi
            timeout 60 debuggerd "$pid" > "$out/$proc-$pid-native.txt" 2>&1
        done
    done
    timeout 60 logcat -d -b main,system,crash,events -v threadtime $2 > "$out/logcat.txt" 2>&1
    timeout 30 logcat -d -b radio -v threadtime -t 5000 > "$out/logcat-radio.txt" 2>&1
    tar czf "$stage/$name.tgz" -C "$stage" "$name"
    rm -rf "$out"
    keep "$stage/$name.tgz" "$name.tgz"
}

for t in 120 240 420; do
    sleep $(( t - $(cut -d. -f1 /proc/uptime) ))
    [ "$(getprop sys.boot_completed)" = 1 ] && break
    if [ "$t" = 120 ]; then
        snapshot "${t}s" ""
    else
        snapshot "${t}s" "-t 30000"
    fi
done
rm -rf "$stage"
