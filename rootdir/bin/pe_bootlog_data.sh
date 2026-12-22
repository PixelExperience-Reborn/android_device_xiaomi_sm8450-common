#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience-Reborn bring-up, userdebug and eng builds only: the log of
# this boot on /data, one directory per slot (rootdir/etc/init/debug/
# pe_bootlog.rc). The log of the previous boot of the slot is kept as .prev,
# so that the log of a boot that hung survives the next boot of the slot too.

dir=/data/misc/pe_bootlog/boot$(getprop ro.boot.slot_suffix)

rm -rf "$dir.prev"
if [ -d "$dir" ]; then
    mv "$dir" "$dir.prev"
fi
mkdir -p "$dir"
chmod 0770 "$dir"

# Which build wrote the log.
getprop ro.build.fingerprint > "$dir/build.txt"

# A boot that has not completed after 2, 4 and 7 minutes: what it waits for.
# A hang on the boot animation is most often system_server blocked in a call
# (a HAL that never registers, a binder call that never returns), which its
# stacks show; the init services show which daemon keeps restarting. init
# kills this subshell with the service once the boot has completed.
snapshot() {
    out="$dir/hang-$1"
    mkdir -p "$out"
    getprop | grep -E '^\[(init\.svc\.|init\.svc_debug_pid\.|ro\.boottime\.|sys\.boot_completed|dev\.bootcomplete|service\.bootanim)' \
        > "$out/props.txt"
    service list > "$out/services.txt" 2>&1
    ps -A -o PID,PPID,S,WCHAN,CMD > "$out/ps.txt" 2>&1
    dmesg > "$out/dmesg.txt" 2>&1
    for name in system_server surfaceflinger vendor.xiaomi.hardware.vibratorfeature.service; do
        for pid in $(pidof "$name"); do
            if [ "$name" = system_server ]; then
                timeout 60 debuggerd -j "$pid" > "$out/$name-$pid-java.txt" 2>&1
            fi
            timeout 60 debuggerd "$pid" > "$out/$name-$pid-native.txt" 2>&1
        done
    done
}
(
    for t in 120 240 420; do
        sleep $((t - $(cut -d. -f1 /proc/uptime)))
        [ "$(getprop sys.boot_completed)" = 1 ] && exit 0
        snapshot "${t}s"
    done
) &

# At most 8 files of 8 MiB; init stops it once the boot has completed.
exec /system/bin/logcat -b all -v threadtime -f "$dir/logcat.txt" -r 8192 -n 7
