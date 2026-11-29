#!/bin/sh
# Writes thing2's certificate and private key from Terraform output into ./run
# and starts the subscriber (device2.sh).
set -eu
cd "$(dirname "$0")"

out=$(terraform output -json)
printf '%s\n' "$out" | jq -r '.cert.value.private_key' > run/thing.private.key
printf '%s\n' "$out" | jq -r '.cert.value.certificate_pem' > run/thing.cert.pem
chmod 600 run/thing.private.key

cd run
sh ./device2.sh
