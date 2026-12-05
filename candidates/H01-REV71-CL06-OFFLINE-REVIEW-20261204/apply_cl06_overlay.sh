#!/bin/sh
# Candidate only. Seven exact local packages; no network, extra packages or removal.
set -eu
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
cd /overlay
[ "$(dpkg --print-architecture)" = amd64 ]
[ "$#" = 1 ]
[ "$(printf '%s' "$1" | grep -Ec '^[a-f0-9]{64}$')" = 1 ]
printf '%s  SHA256SUMS\n' "$1" | sha256sum --strict -c -
[ "$(wc -l < SHA256SUMS)" -eq 7 ]
sha256sum --strict -c SHA256SUMS
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cat > "$work/pins" <<'PINS'
libpam-modules amd64 1.5.2-6+deb12u2 1.5.2-6+deb12u3
libpam-modules-bin amd64 1.5.2-6+deb12u2 1.5.2-6+deb12u3
libpam-runtime all 1.5.2-6+deb12u2 1.5.2-6+deb12u3
libpam0g amd64 1.5.2-6+deb12u2 1.5.2-6+deb12u3
libzstd1 amd64 1.5.4+dfsg2-5 1.5.4+dfsg2-5+deb12u1
zstd amd64 1.5.4+dfsg2-5 1.5.4+dfsg2-5+deb12u1
zlib1g amd64 1:1.2.13.dfsg-1 1:1.2.13.dfsg-1+deb12u1
PINS
inventory() {
    dpkg-query -W -f='${Package}\t${Architecture}\t${Version}\t${db:Status-Abbrev}\n' |
        awk -F '\t' '$4 == "ii " {print $1, $2, $3}' | sort
}
dpkg --audit > "$work/before.audit"
[ ! -s "$work/before.audit" ]
inventory > "$work/before"
[ "$(wc -l < "$work/before")" -eq 155 ]
set -- /overlay/*.deb
[ "$#" -eq 7 ]
for deb do
    name=$(dpkg-deb -f "$deb" Package)
    arch=$(dpkg-deb -f "$deb" Architecture)
    version=$(dpkg-deb -f "$deb" Version)
    printf '%s %s %s\n' "$name" "$arch" "$version" >> "$work/actual"
    # Every installed input must be among the reviewed hashes, not only present in the directory.
    [ "$(grep -Fxc "$(sha256sum "$deb" | cut -d ' ' -f 1)  ${deb##*/}" SHA256SUMS)" -eq 1 ]
done
awk '{print $1, $2, $4}' "$work/pins" | sort > "$work/wanted"
sort "$work/actual" > "$work/actual.sorted"
cmp "$work/wanted" "$work/actual.sorted"
while read -r name arch old new; do
    grep -Fx "$name $arch $old" "$work/before" >/dev/null
done < "$work/pins"
awk 'NR==FNR {v[$1 FS $2]=$4; next} {k=$1 FS $2; if(k in v) $3=v[k]; print $1,$2,$3}' "$work/pins" "$work/before" | sort > "$work/expected"
apt-get -s --no-download --no-remove --no-install-recommends install "$@" > "$work/solver.log"
cat "$work/solver.log"
# Simulation must show exactly the seven expected upgrades and no additional installations.
awk '/^Inst / {print $2}' "$work/solver.log" | sed 's/:amd64$//' | sort > "$work/solver.names"
awk '{print $1}' "$work/pins" | sort > "$work/names"
cmp "$work/names" "$work/solver.names"
if grep -Eq '^(Remv|Purg) ' "$work/solver.log"; then exit 2; fi
apt-get -y --no-download --no-remove --no-install-recommends install "$@"
inventory > "$work/after"
cmp "$work/expected" "$work/after"
dpkg --audit > "$work/after.audit"
[ ! -s "$work/after.audit" ]
apt-get check
[ "$(dpkg-query -W -f='${Version}' postgresql-16)" = '16.16-1.pgdg12+1' ]
