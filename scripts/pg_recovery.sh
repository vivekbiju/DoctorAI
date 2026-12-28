#!/usr/bin/env bash
# Local, synthetic-only recovery utilities. Never restore into an existing database.
set -Eeuo pipefail
umask 077
backup_dir=${DOCTORAI_BACKUP_DIR:-/backups}
staging=
scratch_db=
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }
cleanup() {
    if [[ -n "$scratch_db" ]]; then
        dropdb --maintenance-db=postgres --if-exists "$scratch_db" >/dev/null 2>&1 ||
            printf 'Could not remove isolated recovery database: %s\n' "$scratch_db" >&2
    fi
    if [[ -n "$staging" ]]; then rm -rf -- "$staging"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

valid_name() { [[ "$1" =~ ^doctorai-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{32}\.dump$ ]]; }
new_id() { tr -d '-' </proc/sys/kernel/random/uuid; }
valid_database() { [[ "$1" == doctorai || "$1" =~ ^doctorai_recovery_[a-f0-9]{32}$ ]]; }
valid_database "${PGDATABASE:-}" || fail "Unexpected database name; use doctorai or a generated recovery database."
[[ -d "$backup_dir" ]] || fail "Backup directory is missing."

backups() {
    local file name
    while IFS= read -r file; do
        name=${file##*/}
        if valid_name "$name" && [[ ! -L "$file" && -f "$file.sha256" && ! -L "$file.sha256" ]]; then
            printf '%s\n' "$name"
        fi
    done < <(find "$backup_dir" -maxdepth 1 -type f -name 'doctorai-*.dump' -print | LC_ALL=C sort -r)
}
checksum_ok() {
    local path=$1 expected actual
    [[ -f "$path" && ! -L "$path" && -f "$path.sha256" && ! -L "$path.sha256" ]] || return 1
    expected=$(cat -- "$path.sha256")
    [[ "$expected" =~ ^[a-f0-9]{64}$ ]] || return 1
    actual=$(sha256sum -- "$path")
    [[ "${actual%% *}" == "$expected" ]]
}
choose_backup() {
    local name=$1
    if [[ "$name" == latest ]]; then
        name=$(backups | sed -n '1p')
        [[ -n "$name" ]] || fail "No completed backup found. Create a backup first."
    fi
    valid_name "$name" || fail "Use latest or an exact generated backup filename."
    checksum_ok "$backup_dir/$name" || fail "Backup checksum is missing or mismatched."
    printf '%s\n' "$backup_dir/$name"
}

restore_check() {
    local path=$1 keep=$2 target version sessions counts
    target="doctorai_recovery_$(new_id)"
    valid_database "$target" && [[ "$target" != "$PGDATABASE" && "$target" != doctorai ]] || fail "Unsafe recovery target."
    # createdb refuses existing names. Never use --clean or --create in pg_restore.
    createdb --maintenance-db=postgres "$target" >/dev/null 2>&1 || fail "Cannot create isolated recovery database."
    scratch_db=$target
    pg_restore --exit-on-error --single-transaction --no-owner --no-privileges --dbname="$target" "$path" >/dev/null 2>&1 ||
        fail "Isolated restore failed; source database was not changed."
    version=$(psql -X -v ON_ERROR_STOP=1 -At -d "$target" -c 'SELECT version FROM public.doctorai_schema WHERE id=1') ||
        fail "Restored DoctorAI schema not found."
    [[ "$version" == 1 ]] || fail "Unsupported recovered schema version."
    sessions=$(psql -X -v ON_ERROR_STOP=1 -At -d "$target" -c 'SELECT count(*) FROM public.sessions')
    [[ "$sessions" == 0 ]] || fail "Backup must not contain old sessions."
    counts=$(psql -X -v ON_ERROR_STOP=1 -At -d "$target" -c "
        SELECT 'cases=' || count(*) FROM public.cases
        UNION ALL SELECT 'case_events=' || count(*) FROM public.case_events
        UNION ALL SELECT 'case_drafts=' || count(*) FROM public.case_drafts
        UNION ALL SELECT 'case_reports=' || count(*) FROM public.case_reports
        UNION ALL SELECT 'case_interviews=' || count(*) FROM public.case_interviews
        UNION ALL SELECT 'users=' || count(*) FROM public.users
        UNION ALL SELECT 'auth_events=' || count(*) FROM public.auth_events")
    printf 'Verified restored schema and row counts (snapshot):\n%s\nSessions: 0\n' "$counts"
    if [[ "$keep" == yes ]]; then
        scratch_db=
        printf 'Restored database: %s\nOriginal source unchanged. No app has been switched.\n' "$target"
    else
        dropdb --maintenance-db=postgres "$target" >/dev/null 2>&1 || fail "Restore verified but cleanup failed."
        scratch_db=
        printf 'Isolated restore verified and temporary database removed.\n'
    fi
}

case "${1:-list}" in
    backup)
        [[ $# == 1 ]] || fail "Usage: backup"
        name="doctorai-$(date -u +%Y%m%dT%H%M%SZ)-$(new_id).dump"
        staging=$(mktemp -d "$backup_dir/.doctorai-staging.XXXXXXXX")
        path="$staging/$name"
        pg_dump --format=custom --no-owner --no-privileges --exclude-table-data=public.sessions --dbname="$PGDATABASE" --file="$path" >/dev/null 2>&1 ||
            fail "PostgreSQL backup failed. Check the service and configuration."
        [[ -s "$path" ]] || fail "Backup archive is empty."
        pg_restore --list "$path" >/dev/null 2>&1 || fail "Backup archive is not readable."
        restore_check "$path" no
        hash=$(sha256sum -- "$path")
        printf '%s\n' "${hash%% *}" >"$path.sha256"
        [[ ! -e "$backup_dir/$name" && ! -e "$backup_dir/$name.sha256" ]] || fail "Backup name already exists."
        mv -- "$path" "$backup_dir/$name"
        mv -- "$path.sha256" "$backup_dir/$name.sha256"
        printf 'Backup ready: %s\nSHA-256 sidecar: %s.sha256\n' "$name" "$name"
        ;;
    verify|restore)
        [[ $# == 2 ]] || fail "Usage: $1 latest (or exact filename)"
        path=$(choose_backup "$2")
        if [[ "$1" == verify ]]; then restore_check "$path" no; else restore_check "$path" yes; fi
        ;;
    list)
        [[ $# -le 1 ]] || fail "Usage: list"
        found=0
        while IFS= read -r name; do
            found=1
            if checksum_ok "$backup_dir/$name"; then
                printf '%s | checksum OK | %s bytes\n' "$name" "$(wc -c <"$backup_dir/$name")"
            else
                printf '%s | checksum FAILED\n' "$name"
            fi
        done < <(backups)
        [[ "$found" == 1 ]] || printf 'No completed backups yet.\n'
        ;;
    prune)
        [[ $# == 2 || $# == 3 ]] || fail "Usage: prune KEEP [--apply]"
        [[ "$2" =~ ^[1-9][0-9]?$ ]] || fail "Keep must be 1–99."
        apply=${3:-}
        [[ -z "$apply" || "$apply" == --apply ]] || fail "Use --apply only after reviewing the preview."
        kept=0
        while IFS= read -r name; do
            if ! checksum_ok "$backup_dir/$name"; then
                printf 'Skip damaged archive: %s\n' "$name"; continue
            fi
            kept=$((kept+1))
            if (( kept > 10#$2 )); then
                if [[ "$apply" == --apply ]]; then
                    rm -- "$backup_dir/$name" "$backup_dir/$name.sha256"
                    printf 'Removed: %s\n' "$name"
                else printf 'Would remove: %s\n' "$name"; fi
            else printf 'Keep: %s\n' "$name"; fi
        done < <(backups)
        [[ "$apply" == --apply ]] || printf 'Preview only. No backups deleted.\n'
        ;;
    *) fail "Available commands: backup, list, verify latest, restore latest, prune KEEP [--apply]" ;;
esac
