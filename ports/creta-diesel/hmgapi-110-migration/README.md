# Move the diesel Creta from the custom base to official HMG-API 1.1.0

For `SU2IFL.IND.0000.V010.001.260430` with this fork's base 1.0.1.2 and base repair 1.0.2.1 only. **Not yet run on a car**: everything below is off-car.

Order on the head unit: remove the replaced mods, `prep`, official HMG-API 1.1.0 (its release file, unchanged), `map`, restart, *Check the map on this car*, then the mods.

- `prep/prep.sh` takes the base repair's recovery lines out of the two boot scripts (checked byte for byte), archives the repair's folder and removes the old HMG-API app. The app has to go first: it is signed with this fork's key, and Android refuses the official app over it.
- `map/map.sh` puts the 393-point map (Open-HMG/HMG-API#588) in place of the 1.1.0 release's 340-point one. A later HMG-API update replaces all maps.
- `build.py` builds the USB folder. It checks the official zip against the release's SHA256. `--out` is replaced, so it refuses anything under `/Volumes`.
- `test-migration.py` rehearses it on a fixture made from private stock files: 49 checks, including a control where the official app is refused without `prep`.

Also rehearsed off-car: the way back (official uninstall, old base, base repair), and the mods that stay on the car together with wireless 2.2.0 and Battery Watchdog 0.8.1 on the 1.1.0 engine (apply, then a byte-for-byte restore).

Keep NEMESIS on 1.16.7. HMG-API 2.0 refuses units with NEMESIS on them.
