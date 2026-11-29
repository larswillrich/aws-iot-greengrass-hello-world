#!/bin/sh
# Writes thing1's certificate and private key from Terraform output into ./run
# and starts the publisher (device1.sh).
set -eu
cd "$(dirname "$0")"

out=$(terraform output -json)
printf '%s\n' "$out" | jq -r '.cert.value.private_key' > run/thing.private.key
printf '%s\n' "$out" | jq -r '.cert.value.certificate_pem' > run/thing.cert.pem
chmod 600 run/thing.private.key

cd run
sh ./device1.sh
