#!/bin/bash
echo "Starting the redirect service on port 8000"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
