#!/bin/sh
set -eu
exec python -m app.cli backup-db
