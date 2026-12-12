#!/usr/bin/env bash
# RestoPOS — serverga o'rnatish / yangilash (Ubuntu 24.04, root).
#   Birinchi marta ham, yangilash uchun ham bir xil buyruq:
#   curl -fsSL https://raw.githubusercontent.com/Nizomiddin0628/restaurants-control-system/main/deploy/install.sh | bash
# Domen: BASE=restopos.uz bilan bering (standart — IP asosidagi bepul nip.io manzili).
# Serverdagi boshqa saytlarga (Caddy'dagi eski loyihalar) tegmaydi: faqat o'z bloki import qilinadi.
set -euo pipefail

IP="$(curl -fsS4 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
BASE="${BASE:-${IP//./-}.nip.io}"
APP=/srv/restopos
REPO=https://github.com/Nizomiddin0628/restaurants-control-system.git
PORT=8010
USR=restopos
ENVF=$APP/.env

say() { echo -e "\n\033[1;32m==> $*\033[0m"; }
die() { echo -e "\n\033[1;31mXATO: $*\033[0m"; exit 1; }
[ "$(id -u)" = 0 ] || die "root sifatida ishga tushiring"
export DEBIAN_FRONTEND=noninteractive

say "1/9 Kerakli dasturlar (PostgreSQL, Redis, Python, Node)"
apt-get update -qq
apt-get install -y -qq postgresql redis-server python3-venv python3-dev build-essential libpq-dev git curl nodejs npm >/dev/null
systemctl enable --now postgresql redis-server >/dev/null
command -v pnpm >/dev/null || npm i -g pnpm@9.15.9 >/dev/null 2>&1
id -u $USR >/dev/null 2>&1 || useradd --system --home $APP --shell /usr/sbin/nologin $USR

git config --global --add safe.directory $APP 2>/dev/null || true
say "2/9 Kod (GitHub)"
if [ -d $APP/.git ]; then
  git -C $APP fetch -q origin main && git -C $APP reset -q --hard origin/main
else
  mkdir -p $APP && GIT_TERMINAL_PROMPT=0 git clone -q $REPO $APP.tmp && cp -a $APP.tmp/. $APP/ && rm -rf $APP.tmp
fi
echo "   versiya: $(git -C $APP log --oneline -1)"

say "3/9 Sozlamalar (.env) va baza"
if [ ! -f $ENVF ]; then
  rnd() { python3 -c "import secrets; print(secrets.token_urlsafe($1))"; }
  cat > $ENVF <<ENV
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=$(rnd 50)
JWT_SECRET=$(rnd 48)
POSTGRES_DB=restopos
POSTGRES_USER=restopos
POSTGRES_PASSWORD=$(rnd 24 | tr -dc 'A-Za-z0-9')
POSTGRES_HOST=localhost
REDIS_URL=redis://localhost:6379/3
PLATFORM_DOMAIN=$BASE
ALLOWED_HOSTS=*
OTP_DEV_ECHO=0
HTTPS=0
ENV
  chmod 600 $ENVF
fi
sed -i "s/^PLATFORM_DOMAIN=.*/PLATFORM_DOMAIN=$BASE/" $ENVF
if [ "${HTTPS_ON:-1}" = 1 ]; then sed -i "s/^HTTPS=.*/HTTPS=1/" $ENVF; else sed -i "s/^HTTPS=.*/HTTPS=0/" $ENVF; fi
# Xavfsizlik: kod hech qachon ekranda ko'rsatilmaydi (faqat Telegram/SMS orqali). Sinov uchun qo'lda: OTP_DEV_ECHO=1
grep -q "^OTP_DEV_ECHO=" $ENVF && sed -i "s/^OTP_DEV_ECHO=.*/OTP_DEV_ECHO=${OTP_DEV_ECHO_ON:-0}/" $ENVF || echo "OTP_DEV_ECHO=0" >> $ENVF
set -a; . $ENVF; set +a
sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$POSTGRES_USER'" | grep -q 1 \
  || sudo -u postgres psql -qc "CREATE ROLE $POSTGRES_USER LOGIN PASSWORD '$POSTGRES_PASSWORD'"
sudo -u postgres psql -qc "ALTER ROLE $POSTGRES_USER PASSWORD '$POSTGRES_PASSWORD'"
sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='$POSTGRES_DB'" | grep -q 1 \
  || sudo -u postgres createdb -O $POSTGRES_USER $POSTGRES_DB

say "4/9 Python kutubxonalari"
[ -d $APP/.venv ] || python3 -m venv $APP/.venv
$APP/.venv/bin/pip install -q --upgrade pip
$APP/.venv/bin/pip install -q -r $APP/backend/requirements.txt

say "5/9 Boshqaruv paneli (frontend) yig'ilmoqda — 2-5 daqiqa"
cd $APP/frontend
pnpm install --frozen-lockfile --reporter=silent
NODE_OPTIONS=--max-old-space-size=1024 pnpm --filter @restopos/admin exec vite build --logLevel warn

say "6/9 Migratsiya va demo ma'lumotlar"
cd $APP/backend
PY="$APP/.venv/bin/python manage.py"
if [ ! -f $APP/.seeded ]; then
  $PY bootstrap_dev
  $PY seed_showcase --domain "namuna.$BASE" || true
  $PY seed_hr --slug namuna || true
  touch $APP/.seeded
fi
$PY migrate_schemas --shared -v 0
$PY migrate_schemas -v 0
$PY set_platform_domain "$BASE"
$PY training_videos --all || true
[ -f $APP/.ai_seeded ] || { $PY seed_ai && touch $APP/.ai_seeded; } || true   # AI Kotib modulini bir marta yoqish (keyin egasi o'zi boshqaradi)
$PY refresh_demo || true          # demo: eskirgan ochiq buyurtma/stol/bron — bugungi vaqtga (haqiqiy restoranlarga tegmaydi)
$PY demo_fill || true             # demo: bo'sh bo'limlarni to'ldirish (standartlar, o'zgarishlar tarixi, yordam) — bir marta, haqiqiy restoranlarga tegmaydi
$PY demo_live --slug namuna --on || true   # jonli demo: namuna restoranda har kuni yangi savdo, fikr, yetkazish (har 5 daqiqada ai_tick davom ettiradi)
$PY collectstatic --noinput -v 0
mkdir -p $APP/backend/media
chown -R $USR:$USR $APP
chmod 750 $APP; chmod o+x $APP $APP/backend; chmod -R o+rX $APP/backend/media

say "7/9 Xizmat (gunicorn, port $PORT)"
cat > /etc/systemd/system/restopos.service <<UNIT
[Unit]
Description=RestoPOS (gunicorn)
After=network.target postgresql.service redis-server.service

[Service]
User=$USR
Group=$USR
WorkingDirectory=$APP/backend
EnvironmentFile=$ENVF
ExecStart=$APP/.venv/bin/gunicorn config.wsgi:application -b 127.0.0.1:$PORT -w 2 --threads 2 --timeout 60 --max-requests 800 --max-requests-jitter 80 --access-logfile -
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
# AI Kotib navbatchisi: har 5 daqiqada — ertalabki hisobot vaqti kelganda Telegram'ga yuboradi
cat > /etc/systemd/system/restopos-ai.service <<UNIT
[Unit]
Description=RestoPOS AI Kotib (ertalabki hisobot)
After=network.target postgresql.service

[Service]
Type=oneshot
User=$USR
Group=$USR
WorkingDirectory=$APP/backend
EnvironmentFile=$ENVF
ExecStart=$APP/.venv/bin/python manage.py ai_tick
TimeoutStartSec=900
UNIT
cat > /etc/systemd/system/restopos-ai.timer <<UNIT
[Unit]
Description=RestoPOS AI Kotib — har 5 daqiqada

[Timer]
OnCalendar=*:0/5
AccuracySec=30s

[Install]
WantedBy=timers.target
UNIT
# Zaxira nusxa (v65): har kuni 03:30 da butun baza (hamma restoranlar) — /var/backups/restopos, oxirgi 14 kun saqlanadi.
# Qo'lda: restopos-backup (hozir nusxa olish), restopos-backup list (ro'yxat)
mkdir -p /var/backups/restopos && chown postgres:postgres /var/backups/restopos && chmod 700 /var/backups/restopos
cat > /usr/local/bin/restopos-backup <<BKP
#!/usr/bin/env bash
set -euo pipefail
DIR=/var/backups/restopos
if [ "\${1:-}" = "list" ]; then ls -lh \$DIR; exit 0; fi
F=\$DIR/restopos-\$(date +%Y-%m-%d_%H%M).dump
sudo -u postgres pg_dump -Fc $POSTGRES_DB -f "\$F"
find \$DIR -name 'restopos-*.dump' -mtime +14 -delete
echo "zaxira nusxa: \$F (\$(du -h "\$F" | cut -f1))"
BKP
chmod 700 /usr/local/bin/restopos-backup
cat > /etc/systemd/system/restopos-backup.service <<UNIT
[Unit]
Description=RestoPOS — bazaning zaxira nusxasi
After=postgresql.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/restopos-backup
UNIT
cat > /etc/systemd/system/restopos-backup.timer <<UNIT
[Unit]
Description=RestoPOS — har kuni zaxira nusxa (03:30, Toshkent vaqti)

[Timer]
# v66: server soati UTC — vaqt mintaqasi aniq yozilmasa, Toshkent bo'yicha 08:30 da olinardi
OnCalendar=*-*-* 03:30:00 Asia/Tashkent
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable restopos >/dev/null
systemctl restart restopos
systemctl enable --now restopos-ai.timer >/dev/null 2>&1 || true
systemctl enable restopos-backup.timer >/dev/null 2>&1 || true
systemctl restart restopos-backup.timer >/dev/null 2>&1 || true   # yangi vaqt darhol kuchga kiradi
[ -n "$(ls /var/backups/restopos/*.dump 2>/dev/null)" ] || /usr/local/bin/restopos-backup || echo "   (zaxira nusxa olinmadi — keyin: restopos-backup)"

# restopos-manage — serverda Django buyruqlari (masalan: restopos-manage user_access --all --phone ... --password ... --role owner)
cat > /usr/local/bin/restopos-manage <<'MNG'
#!/usr/bin/env bash
exec sudo -u restopos bash -c 'set -a; . /srv/restopos/.env; set +a; cd /srv/restopos/backend; exec /srv/restopos/.venv/bin/python manage.py "$@"' _ "$@"
MNG
chmod +x /usr/local/bin/restopos-manage

say "8/9 Caddy + HTTPS (eski saytlarga tegmaydi)"
# restopos-caddy — domenlar ro'yxatidan Caddy blokini yangilaydi (yangi restoran qo'shilganda ham shuni ishga tushiring)
cat > /usr/local/bin/restopos-caddy <<'SYNC'
#!/usr/bin/env bash
set -euo pipefail
APP=/srv/restopos; PORT=8010
set -a; . $APP/.env; set +a
cd $APP/backend
if [ "${HTTPS:-0}" = 1 ]; then SITE=$($APP/.venv/bin/python manage.py caddy_hosts); else SITE=$($APP/.venv/bin/python manage.py caddy_hosts --http); fi
cat > /etc/caddy/restopos.caddy <<CADDY
# RestoPOS — restopos-caddy yaratgan. Qo'lda o'zgartirmang.
$SITE {
	encode gzip
	request_body {
		max_size 25MB
	}
	handle /media/* {
		root * $APP/backend
		header X-Content-Type-Options nosniff
		file_server
	}
	handle {
		reverse_proxy 127.0.0.1:$PORT
	}
}
CADDY
cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-restopos
grep -q "import /etc/caddy/restopos.caddy" /etc/caddy/Caddyfile || printf '\nimport /etc/caddy/restopos.caddy\n' >> /etc/caddy/Caddyfile
if caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/tmp/caddy-check.log 2>&1; then
  systemctl reload caddy
  echo "   Caddy: $SITE"
else
  cp /etc/caddy/Caddyfile.bak-restopos /etc/caddy/Caddyfile
  tail -5 /tmp/caddy-check.log
  echo "XATO: Caddy sozlamasi xato — eski holatga qaytarildi (eski saytlar ishlayapti)"; exit 1
fi
SYNC
chmod +x /usr/local/bin/restopos-caddy
/usr/local/bin/restopos-caddy || die "Caddy sozlanmadi"

say "9/9 Tekshiruv"
for i in $(seq 1 20); do curl -fs -o /dev/null -H "Host: $BASE" http://127.0.0.1:$PORT/healthz/ && break; sleep 1; done
curl -fs -o /dev/null -H "Host: $BASE" http://127.0.0.1:$PORT/healthz/ || { journalctl -u restopos -n 30 --no-pager; die "Sayt ishga tushmadi (yuqoridagi log)"; }
if [ "$HTTPS" = 1 ]; then SCH=https; else SCH=http; fi
echo "   SSL sertifikat olinmoqda (1-2 daqiqa)…"
code=000
for i in $(seq 1 24); do
  code=$(curl -s -o /dev/null -w "%{http_code}" "$SCH://namuna.$BASE/admin/" || true)
  [ "$code" = 200 ] && break; sleep 5
done
echo "   $SCH://namuna.$BASE/admin/ → HTTP $code"
[ "$code" = 200 ] || echo "   (sertifikat hali tayyor bo'lmasa, 2-3 daqiqadan keyin brauzerda oching; log: journalctl -u caddy -n 50)"
echo "   Telegram bot:"
sudo -u $USR bash -c "set -a; . $ENVF; set +a; cd $APP/backend; $APP/.venv/bin/python manage.py telegram_check --fix" || echo "   (bot tekshiruvi o'tmadi — keyin: restopos-manage telegram_check --fix)"
cat <<DONE

$(printf '\033[1;32m')TAYYOR!$(printf '\033[0m')  Kirish: telefon + parol yoki «Telegram orqali kirish» (kod ekranda ko'rsatilmaydi)
  Namuna restoran:  $SCH://namuna.$BASE/admin/
  Lazzat:           $SCH://lazzat.$BASE/admin/
  Sayt (mijozlar):  $SCH://namuna.$BASE/
  Platforma (HQ):   $SCH://$BASE/hq/
Yangilash (GitHub'ga push qilgandan keyin) — xuddi shu buyruq. Yangi restoran qo'shilsa: restopos-caddy
Log: journalctl -u restopos -f
Zaxira nusxa: har kuni 03:30 da, Toshkent vaqti (/var/backups/restopos, 14 kun). Qo'lda: restopos-backup · ro'yxat: restopos-backup list
Telegram bot holati: restopos-manage telegram_check   (tuzatish: --fix)
O'z raqamingizga parol: restopos-manage user_access --all --phone +998XXXXXXXXX --password 'Parol123' --role owner --name 'Ism'
HQ uchun parol:        restopos-manage seed_hq --phone +998XXXXXXXXX --name 'Ism' --role developer --password 'Parol1234'
DONE
