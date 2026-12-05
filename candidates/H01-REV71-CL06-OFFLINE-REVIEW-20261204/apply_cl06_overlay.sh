#!/bin/sh
# Candidate only. Seven exact local packages; no network, extra packages or removal.
set -eu
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
cd /overlay
[ "$(dpkg --print-architecture)" = amd64 ]
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || exit 2
mode=${2:---apply}
case "$mode" in --apply|--preflight-only) ;; *) exit 2 ;; esac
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
    dpkg-query -W -f='${Package}\t${Architecture}\t${Version}\t${db:Status-Abbrev}\n' > "$work/inventory.raw" || return 2
    awk -F '\t' '$4 == "ii " {print $1, $2, $3}' "$work/inventory.raw" > "$work/inventory.filtered" || return 2
    sort "$work/inventory.filtered"
}
dpkg --audit > "$work/before.audit"
[ ! -s "$work/before.audit" ]
inventory > "$work/before"
[ "$(wc -l < "$work/before")" -eq 155 ]
# Exact sorted installed package/architecture/version inventory from pinned Windows evidence.
printf '%s  %s\n' 'd1a7ac6bb4df8d6131c936381bd1a0512fa5c5a7c6baabe994a1c2f2a2d69088' "$work/before" | sha256sum --strict -c -
[ "$(dpkg-query -W -f='${Version}' postgresql-16)" = '16.16-1.pgdg12+1' ]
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
# Require the exact old and new versions, not only the package names.
awk '
    /^Inst / {
        if ($3 !~ /^\[[^]]+\]$/ || $4 !~ /^\([^()]+$/) exit 2
        name=$2; sub(/:amd64$/, "", name)
        old=$3; sub(/^\[/, "", old); sub(/\]$/, "", old)
        new=$4; sub(/^\(/, "", new)
        print name, old, new
    }
    /^(Remv|Purg) / {exit 2}
' "$work/solver.log" > "$work/solver.versions.raw"
sort "$work/solver.versions.raw" > "$work/solver.versions"
awk '{print $1, $3, $4}' "$work/pins" | sort > "$work/expected.versions"
cmp "$work/expected.versions" "$work/solver.versions"
# Preserve read-only preflight evidence and never cross into the install in this mode.
if [ "$mode" = --preflight-only ]; then
    printf '%s\n' 'CL06_PREFLIGHT_ONLY: solver matched seven exact upgrades; no install performed'
    (cd "$work" && sha256sum before expected solver.log solver.versions)
    printf '%s\n' 'BEFORE_INVENTORY_BEGIN'
    cat "$work/before"
    printf '%s\n' 'BEFORE_INVENTORY_END' 'EXPECTED_INVENTORY_BEGIN'
    cat "$work/expected"
    printf '%s\n' 'EXPECTED_INVENTORY_END'
    exit 0
fi
apt-get -y --no-download --no-remove --no-install-recommends install "$@"
inventory > "$work/after"
cmp "$work/expected" "$work/after"
dpkg --audit > "$work/after.audit"
[ ! -s "$work/after.audit" ]
apt-get check
[ "$(dpkg-query -W -f='${Version}' postgresql-16)" = '16.16-1.pgdg12+1' ]
