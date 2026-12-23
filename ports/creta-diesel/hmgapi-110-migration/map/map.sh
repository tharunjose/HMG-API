#!/system/bin/sh
# Creta map 260430 (run once, AFTER official HMG-API 1.1.0 is installed, before "Check the map").
# Puts the complete map for SU2IFL.IND 260430 (393 points, made by HMG-API's own map-car.py
# from this car's stock files) in place of the released one (340 points, one wrong). Keeps
# the released map in /data/creta-migrate-110/map-released. A later official HMG-API update
# replaces all maps: if wireless stops after one, run this again (or use the newer official map).
umask 077
[ "$CRETA_TEST" = 1 ] || unset ROOT
ROOT=${ROOT:-}
P=${1:-${0%/*}}
D=$ROOT/data/hmgapi/maps/hyundai/su2ifl/ind/260430
OUT=$ROOT/data/creta-migrate-110
toast() {
    [ -n "$ROOT" ] && return 0
    am broadcast -a com.hkmc.intent.action.TOAST -e com.hkmc.intent.extra.TOAST_MESSAGE "$1" --ez com.hkmc.intent.extra.TOAST_POPUPSHOWING true >/dev/null 2>&1
}
fail() { echo "Creta map refused: $1"; toast "Creta map refused: $1. Nothing was changed."; exit 1; }
sum() { set -- $(md5 "$1" 2>/dev/null); echo "$1"; }

if [ -z "$ROOT" ]; then
    [ "$(getprop ro.build.product)" = SU2IFL.IND.0000.V010.001.260430 ] || fail 'not this Creta build'
fi
case "$(cat "$ROOT/data/hmgapi/installed.txt" 2>/dev/null)" in
    'version 1.1.'*) ;;
    *) fail 'install official HMG-API 1.1.0 first' ;;
esac
[ -f "$D/car.json" ] || fail 'the released map for this car is missing'
while read m f; do
    [ "$(sum "$P/map/$f")" = "$m" ] || fail "package file $f is damaged"
done < "$P/map.md5"
mkdir -p "$OUT" || fail 'cannot make the work folder'
if [ ! -d "$OUT/map-released" ]; then
    cp -r "$D" "$OUT/map-released" || fail 'cannot keep the released map'
fi
rm -rf "$D.creta-new"
cp -r "$P/map" "$D.creta-new" || fail 'cannot copy the map'
while read m f; do
    [ "$(sum "$D.creta-new/$f")" = "$m" ] || { rm -rf "$D.creta-new"; fail "copied $f is damaged"; }
done < "$P/map.md5"
rm -rf "$D.creta-old" && mv "$D" "$D.creta-old" && mv "$D.creta-new" "$D" || fail 'cannot put the map in place'
rm -rf "$D.creta-old"
chmod -R 700 "$D" 2>/dev/null
echo 'Creta map installed. Next: HMG-API app > Settings > Check the map on this car.'
toast 'Creta map installed. Next: HMG-API > Settings > Check the map on this car.'
