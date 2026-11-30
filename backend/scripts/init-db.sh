#!/bin/sh
set -eu

# Compose starts the API after the migrations and reporting views are ready.
/app/node_modules/.bin/prisma migrate deploy --schema=/app/prisma/schema.prisma
/app/node_modules/.bin/prisma db execute --schema=/app/prisma/schema.prisma --file=/app/prisma/views.sql
