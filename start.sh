#!/bin/bash

echo "========================================"
echo "  Grade Monitor System v3.0"
echo "========================================"
echo ""

echo "[1/2] Checking Python dependencies..."
python3 -c "import requests, bs4, flask, flask_cors" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "Missing Python dependencies, installing..."
    pip3 install -r requirements.txt
else
    echo "✓ Python dependencies ready"
fi
echo ""

echo "[2/2] Starting services..."
if [ ! -d "frontend/build" ]; then
    echo "Frontend build not found. Please build it first:"
    echo "  cd frontend && npm install && npm run build"
    echo ""
fi

python3 monitor.py
