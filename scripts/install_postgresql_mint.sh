#!/usr/bin/env bash
# ==============================================================================
# Skrip Instalasi Otomatis PostgreSQL 18 + pgAudit 18 pada Linux Mint
# Target Node : edjie-ThinkCentre-M73 (Lenovo ThinkCentre M73, Linux Mint)
# Penggunaan  : chmod +x install_postgresql_mint.sh && sudo ./install_postgresql_mint.sh
# ==============================================================================
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "[ERROR] Jalankan skrip ini dengan sudo: sudo $0"
  exit 1
fi

echo "=== [1/7] Deteksi OS Linux Mint & Ubuntu Base Codename ==="
if [[ ! -f /etc/os-release ]]; then
  echo "[ERROR] /etc/os-release tidak ditemukan."
  exit 1
fi

# shellcheck disable=SC1091
source /etc/os-release
echo "OS Terdeteksi   : ${PRETTY_NAME:-Unknown}"
echo "Ubuntu Codename : ${UBUNTU_CODENAME:-TIDAK TERDETEKSI}"

if [[ -z "${UBUNTU_CODENAME:-}" ]]; then
  echo "[ERROR] UBUNTU_CODENAME kosong. Pastikan OS berbasis Ubuntu/Linux Mint."
  exit 1
fi

echo "=== [2/7] Instalasi Prasyarat & Sinkronisasi Waktu (chrony) ==="
apt-get update -y
apt-get install -y curl ca-certificates gnupg lsb-release chrony
systemctl enable --now chrony

echo "=== [3/7] Menambahkan Repositori Resmi PostgreSQL (PGDG) ==="
install -d /usr/share/postgresql-common/pgdg
curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
  -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc

cat <<EOF > /etc/apt/sources.list.d/pgdg.list
deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${UBUNTU_CODENAME}-pgdg main
EOF

apt-get update -y

echo "=== [4/7] Instalasi PostgreSQL 18 & pgAudit 18 ==="
apt-get install -y postgresql-18 postgresql-client-18 postgresql-contrib-18 postgresql-18-pgaudit

echo "=== [5/7] Menerapkan Konfigurasi pgAudit & csvlog ==="
CONF_DIR="/etc/postgresql/18/main/conf.d"
CONF_FILE="${CONF_DIR}/99-thesis-pgaudit.conf"
mkdir -p "${CONF_DIR}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_CONF="${SCRIPT_DIR}/../config/99-thesis-pgaudit.conf"

if [[ -f "${PROJECT_CONF}" ]]; then
  cp "${PROJECT_CONF}" "${CONF_FILE}"
else
  cat <<'EOF' > "${CONF_FILE}"
shared_preload_libraries = 'pgaudit'
logging_collector = on
log_destination = 'csvlog'
log_directory = 'log'
log_filename = 'postgresql-%Y-%m-%d.log'
log_file_mode = 0640
log_rotation_age = 1d
log_rotation_size = 0
log_truncate_on_rotation = off
log_timezone = 'Asia/Jakarta'
pgaudit.log = 'write, ddl, role, misc_set'
pgaudit.log_statement_once = off
pgaudit.log_catalog = off
pgaudit.log_level = 'log'
pgaudit.log_parameter = off
pgaudit.log_relation = off
EOF
fi

chown postgres:postgres "${CONF_FILE}"
chmod 640 "${CONF_FILE}"

# Pastikan direktori log tersedia di dalam data directory
DATA_DIR="$(sudo -u postgres psql -tAc "SHOW data_directory;")"
mkdir -p "${DATA_DIR}/log"
chown postgres:postgres "${DATA_DIR}/log"
chmod 750 "${DATA_DIR}/log"

echo "=== [6/7] Restart PostgreSQL 18 & Inisialisasi Database Produksi (core_db) ==="
systemctl enable postgresql
systemctl restart postgresql

# Buat database core_db secara idempoten
if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='core_db'" | grep -q 1; then
  sudo -u postgres createdb core_db
fi

sudo -u postgres psql -d postgres -c "CREATE EXTENSION IF NOT EXISTS pgaudit;"
sudo -u postgres psql -d core_db  -c "CREATE EXTENSION IF NOT EXISTS pgaudit;"

echo "=== [7/7] Verifikasi Instalasi & Parameter Aktif ==="
sudo -u postgres psql -d core_db -c "SELECT version();"
sudo -u postgres psql -d core_db -c "SHOW shared_preload_libraries;"
sudo -u postgres psql -d core_db -c "SHOW logging_collector;"
sudo -u postgres psql -d core_db -c "SHOW log_destination;"
sudo -u postgres psql -d core_db -c "SHOW pgaudit.log;"
sudo -u postgres psql -d core_db -c "SHOW pgaudit.log_statement_once;"
sudo -u postgres psql -d core_db -c "SELECT extname, extversion FROM pg_extension WHERE extname = 'pgaudit';"

echo ""
echo "Lokasi direktori csvlog: ${DATA_DIR}/log/"
ls -la "${DATA_DIR}/log/"
echo ""
echo "[SELESAI] PostgreSQL 18 + pgAudit 18 berhasil dipasang dan dikonfigurasi."
