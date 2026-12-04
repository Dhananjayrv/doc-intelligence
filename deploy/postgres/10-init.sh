#!/bin/bash
# Wrapper to run Python init script
exec python3 /docker-entrypoint-initdb.d/init.py