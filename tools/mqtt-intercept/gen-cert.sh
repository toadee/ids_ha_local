#!/usr/bin/env bash
# Generate a self-signed server cert that mimics the real Trintel leaf's subject.
# This is the cert-gate test: if the module accepts THIS, it does not validate
# the certificate chain, and a local broker is viable.
set -euo pipefail
cd "$(dirname "$0")/certs"

openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout server.key -out server.crt -days 825 \
  -subj "/C=ZA/ST=Western Cape/L=Cape Town/O=Trintel Server Cert/OU=IT/CN=mqtt.trintel.co.za" \
  -addext "subjectAltName=DNS:mqtt.trintel.co.za"

chmod 600 server.key
echo "Wrote certs/server.crt and certs/server.key"
openssl x509 -in server.crt -noout -subject -dates
