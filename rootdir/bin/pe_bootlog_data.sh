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

# At most 8 files of 8 MiB; init stops it once the boot has completed.
exec /system/bin/logcat -b all -v threadtime -f "$dir/logcat.txt" -r 8192 -n 7
