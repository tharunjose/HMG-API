#!/system/bin/sh
# Creta migration prep (run once, BEFORE installing official HMG-API 1.1.0).
# 1. Takes the base repair 1.0.2.1's recovery lines out of the two boot scripts, so the
#    official installer and a later official uninstall see exactly "stock + HMG-API block".
#    Each file is checked: the result plus those lines put back must equal the file as found.
# 2. Moves the repair's transaction folder aside (its rollback package becomes inert).
# 3. Removes the old HMG-API app. It is signed with the Creta fork's key, and Android refuses
#    the official app over it (the official installer's `pm install -r` fails), so the old app
#    would stay on the new base. The official install puts its own app in. A copy of the old
#    app stays in /data/hmgapi (NEMESIS Manager > HMG-API > Launch puts it back until then).
# 4. Saves a record to the USB stick (CRETA-MIGRATE-PREP).
# Changes nothing if any check fails. ROOT is for the off-car test only.
umask 077
[ "$CRETA_TEST" = 1 ] || unset ROOT CRETA_TEST_PM
ROOT=${ROOT:-}
T=$ROOT/data/creta-base-upgrade-1.0.2.1
OUT=$ROOT/data/creta-migrate-110
FIRST='if [ -f /data/creta-base-upgrade-1.0.2.1/READY ]; then'
L2='  /system/bin/sh /data/creta-base-upgrade-1.0.2.1/recover.sh boot'
L3='  r=$?; if [ "$r" = 19 ]; then /system/bin/reboot; exit 0; fi'
L4='  [ "$r" = 0 ] || exit 1'
L5='fi'

toast() {
    [ -n "$ROOT" ] && return 0
    am broadcast -a com.hkmc.intent.action.TOAST -e com.hkmc.intent.extra.TOAST_MESSAGE "$1" --ez com.hkmc.intent.extra.TOAST_POPUPSHOWING true >/dev/null 2>&1
}
fail() { echo "Migration prep refused: $1"; toast "Migration prep refused: $1. Nothing was changed."; exit 1; }
sum() { set -- $(md5 "$1" 2>/dev/null); echo "$1"; }
# a line out exactly as read (mksh's echo may expand backslashes; print -r never does)
if (print -r -- '') >/dev/null 2>&1; then emit() { print -r -- "$1"; }; else emit() { printf '%s\n' "$1"; }; fi
remount() {
    [ -n "$ROOT" ] && return 0
    /system/xbin/nemesis remount "$1" >/dev/null 2>&1 && return 0
    /system/bin/hmgapid remount "$1" >/dev/null 2>&1
}

if [ -z "$ROOT" ]; then
    [ "$(getprop ro.build.product)" = SU2IFL.IND.0000.V010.001.260430 ] || fail 'not this Creta build'
fi
case "$(cat "$ROOT/data/hmgapi/installed.txt" 2>/dev/null)" in
    'version 1.0.2.1'*) ;;
    'version 1.1.'*) fail 'official HMG-API is already installed' ;;
    *) fail 'the installed HMG-API is not the expected 1.0.2.1' ;;
esac
[ "$(cat "$T/state" 2>/dev/null)" = complete ] || fail 'base repair state is not complete'
[ ! -e "$OUT/prep-done" ] || fail 'prep already ran'
mkdir -p "$OUT/boot-before" "$OUT/work" || fail 'cannot make the work folder'

# strip <file> <out>: copy without the 5 repair lines; prints how many blocks were removed
strip() {
    n=0; held=0
    while IFS= read -r l || [ -n "$l" ]; do
        case $held in
            0) if [ "$l" = "$FIRST" ]; then held=1; continue; fi ;;
            1) if [ "$l" = "$L2" ]; then held=2; continue; fi ;;
            2) if [ "$l" = "$L3" ]; then held=3; continue; fi ;;
            3) if [ "$l" = "$L4" ]; then held=4; continue; fi ;;
            4) if [ "$l" = "$L5" ]; then held=0; n=$((n + 1)); continue; fi ;;
        esac
        # a partial match is not the repair block: refuse rather than guess
        [ $held = 0 ] || { echo partial; return 1; }
        emit "$l"
    done < "$1" > "$2"
    [ $held = 0 ] || { echo partial; return 1; }
    echo $n
}
# rebuild <stripped> <out>: the repair lines back after line 1 (where the repair put them)
rebuild() {
    first=1
    while IFS= read -r l || [ -n "$l" ]; do
        emit "$l"
        if [ $first = 1 ]; then
            emit "$FIRST"; emit "$L2"; emit "$L3"; emit "$L4"; emit "$L5"; first=0
        fi
    done < "$1" > "$2"
}

for f in install-recovery.sh qb_runtime.sh; do
    src=$ROOT/system/etc/$f
    [ -f "$src" ] || fail "$f is missing"
    n=$(strip "$src" "$OUT/work/$f") || fail "$f has a changed repair block"
    [ "$n" = 1 ] || fail "$f has $n repair blocks, expected 1"
    rebuild "$OUT/work/$f" "$OUT/work/$f.check"
    [ "$(sum "$OUT/work/$f.check")" = "$(sum "$src")" ] || fail "$f would change beyond the repair lines"
    cp "$src" "$OUT/boot-before/$f" || fail "cannot back up $f"
    [ "$(sum "$OUT/boot-before/$f")" = "$(sum "$src")" ] || fail "backup of $f is damaged"
done

# the old app, after every check and before any change to /system
if [ -z "$ROOT" ] || [ "$CRETA_TEST_PM" = 1 ]; then
    if [ -n "$(pm path hmgapi.app 2>/dev/null)" ]; then
        pm uninstall hmgapi.app >/dev/null 2>&1
        [ -z "$(pm path hmgapi.app 2>/dev/null)" ] || fail 'the old HMG-API app cannot be removed'
    fi
fi

remount rw || fail 'cannot remount /system'
for f in install-recovery.sh qb_runtime.sh; do
    dst=$ROOT/system/etc/$f
    cp "$OUT/work/$f" "$dst.creta-new" || { remount ro; fail "cannot write $f"; }
    chmod 755 "$dst.creta-new"
    [ -x "$dst" ] || chmod 644 "$dst.creta-new"
    [ "$(sum "$dst.creta-new")" = "$(sum "$OUT/work/$f")" ] || { rm -f "$dst.creta-new"; remount ro; fail "copy of $f is damaged"; }
    mv "$dst.creta-new" "$dst" || { remount ro; fail "cannot replace $f"; }
done
sync
remount ro
mv "$T" "$OUT/repair-archive" || echo 'note: repair folder left in place (its boot lines are gone, so it is inert)'
: > "$OUT/prep-done"

# record for review, on the first USB stick found
for u in /storage/usb0 /storage/usb1 /storage/usb2; do
    [ -n "$ROOT" ] && break
    [ -d "$u" ] && [ -w "$u" ] || continue
    R=$u/CRETA-MIGRATE-PREP
    mkdir -p "$R" && {
        cp "$ROOT/data/hmgapi/installed.txt" "$R/installed.txt"
        ls "$ROOT/data/hmgapi/mods" > "$R/mods.txt" 2>&1
        for f in install-recovery.sh qb_runtime.sh; do echo "$(sum "$OUT/boot-before/$f") before $f"; echo "$(sum "$ROOT/system/etc/$f") after $f"; done > "$R/boot.md5"
        date > "$R/COMPLETE.txt"
    }
    break
done
echo 'Migration prep done. Next: install HMG-API 1.1.0 from the same list.'
toast 'Migration prep done. Next: install HMG-API 1.1.0 from the same list.'
