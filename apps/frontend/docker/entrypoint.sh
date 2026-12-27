#!/bin/sh
set -eu

: "${BACKEND_API_URL:=http://backend:8000}"
export BACKEND_API_URL
: "${SAFETY_CENTER_LAT:=10.7725}"
: "${SAFETY_CENTER_LON:=106.6578}"
: "${SAFETY_RADIUS_KM:=1.2}"
: "${STALE_AFTER_SECONDS:=15}"

cat <<EOF > /usr/share/nginx/html/env.js
window.__UAV_CONFIG__ = {
  safetyCenterLat: ${SAFETY_CENTER_LAT},
  safetyCenterLon: ${SAFETY_CENTER_LON},
  safetyRadiusKm: ${SAFETY_RADIUS_KM},
  staleAfterSeconds: ${STALE_AFTER_SECONDS}
};
EOF

envsubst '${BACKEND_API_URL}' < /etc/nginx/templates/default.conf.template > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
