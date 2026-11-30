#!/bin/sh
set -eu
umask 077
share=$1
mkdir -p /root/docker-tls
cd /root/docker-tls
ip=$(ip -o -4 addr show dev eth0 | awk '{print $4}' | cut -d/ -f1)
test -n "$ip"
openssl req -new -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=FocusLens-CI-CA -keyout ca.key -out ca.pem
for role in server client; do
  openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$role" -keyout "$role.key" -out "$role.csr"
  if [ "$role" = server ]; then
    printf 'extendedKeyUsage=serverAuth\nsubjectAltName=IP:%s\n' "$ip" > usage
  else
    printf 'extendedKeyUsage=clientAuth\n' > usage
  fi
  openssl x509 -req -in "$role.csr" -CA ca.pem -CAkey ca.key -CAcreateserial -days 1 -extfile usage -out "$role.pem"
done
cp ca.pem "$share/ca.pem"
cp client.key "$share/key.pem"
cp client.pem "$share/cert.pem"
printf '%s\n' "$ip"
