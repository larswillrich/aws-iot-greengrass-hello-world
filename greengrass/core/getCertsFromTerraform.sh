#!/bin/sh
# Writes the Greengrass core certificate and private key from Terraform output
# into ./mounting/certs. Can be run from any directory.
set -eu
cd "$(dirname "$0")"

out=$(terraform output -json)
mkdir -p mounting/certs
printf '%s\n' "$out" | jq -r '.cert.value.private_key' > mounting/certs/core.private.key
printf '%s\n' "$out" | jq -r '.cert.value.certificate_pem' > mounting/certs/core.cert.pem
chmod 600 mounting/certs/core.private.key
