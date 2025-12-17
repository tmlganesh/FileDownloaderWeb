#!/bin/bash

echo "Starting TorrentToZip Application..."
echo

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python 3 is not installed"
    echo "Please install Python 3.8+ from your package manager"
    exit 1
fi

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
    if [ $? -ne 0 ]; then
        echo "ERROR: Failed to create virtual environment"
        exit 1
    fi
fi

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate

# Install dependencies
if [ ! -f "venv/installed.marker" ]; then
    echo "Installing dependencies..."
    pip install -r requirements.txt
    if [ $? -ne 0 ]; then
        echo "ERROR: Failed to install dependencies"
        exit 1
    fi
    touch venv/installed.marker
fi

# Create necessary directories
mkdir -p uploads downloads zips

# Start the application
echo
echo "========================================"
echo "TorrentToZip Server Starting..."
echo "========================================"
echo "Web Interface: http://localhost:5000"
echo "Press Ctrl+C to stop the server"
echo "========================================"
echo

python main.py