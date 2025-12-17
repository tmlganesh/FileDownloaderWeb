# TorrentToZip - Convert Torrent Files to ZIP Archives

A high-performance web application that converts torrent files into downloadable ZIP archives with unlimited speed and no restrictions.

## Features

🚀 **Unlimited Speed**: No artificial throttling or speed limitations  
⚡ **Fast Mode**: Option for no compression to maximize conversion speed  
🔒 **Secure**: No registration required, files auto-deleted after 24 hours  
📱 **Responsive**: Works on desktop, tablet, and mobile devices  
🎯 **Multiple Sources**: Downloads from torrents, web seeds, and magnet links  
📊 **Real-time Progress**: Live updates on download and ZIP creation progress  
🗂️ **Job Management**: Track multiple conversions simultaneously  

## Quick Start

### Prerequisites

- Python 3.8 or higher
- Windows/Linux/macOS
- Internet connection

### Installation

1. **Clone or download this project**:
   ```bash
   cd utorrenttozip
   ```

2. **Create a virtual environment** (recommended):
   ```bash
   python -m venv venv
   
   # On Windows
   venv\Scripts\activate
   
   # On Linux/macOS
   source venv/bin/activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the application**:
   ```bash
   python main.py
   ```

5. **Open your browser** and go to:
   ```
   http://localhost:5000
   ```

## How It Works

1. **Upload** your .torrent file (max 100MB)
2. **Choose** Fast Mode for maximum speed (no compression) or Normal Mode (compressed)
3. **Wait** while the app downloads the torrent content
4. **Download** your ZIP file once conversion is complete

## Advanced Configuration

### Environment Variables

Create a `.env` file in the root directory to customize settings:

```env
# Server configuration
FLASK_HOST=0.0.0.0
FLASK_PORT=5000
FLASK_DEBUG=False

# File size limits
MAX_TORRENT_SIZE=100  # MB
MAX_DOWNLOAD_SIZE=10000  # MB

# Cleanup intervals
CLEANUP_INTERVAL=3600  # seconds
FILE_RETENTION=86400  # seconds (24 hours)

# Download settings
MAX_CONCURRENT_DOWNLOADS=5
DOWNLOAD_TIMEOUT=3600  # seconds
```

### Production Deployment

For production use, run with Gunicorn:

```bash
# Install production dependencies
pip install gunicorn

# Run with Gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 main:app
```

Or use the provided Docker configuration:

```bash
# Build Docker image
docker build -t torrenttozip .

# Run container
docker run -p 5000:5000 torrenttozip
```

## API Endpoints

The application provides a REST API for programmatic access:

### Upload Torrent
```http
POST /upload
Content-Type: multipart/form-data

torrent_file: (binary file)
fast_mode: true/false (optional)
```

### Check Status
```http
GET /status/{job_id}
```

### Download ZIP
```http
GET /download/{job_id}
```

### Cancel Job
```http
POST /cancel/{job_id}
```

### List Jobs
```http
GET /jobs
```

## Troubleshooting

### Common Issues

**1. "Import libtorrent" error**
- Install libtorrent: `pip install python-libtorrent`
- On some systems, you may need: `conda install libtorrent-python`

**2. "No module named 'bencode3'" error**
- Install bencode3: `pip install bencode3`

**3. Slow download speeds**
- Enable Fast Mode for maximum speed
- Check your internet connection
- Some torrents may have limited seeders

**4. File not found errors**
- Ensure all directories exist (uploads, downloads, zips)
- Check file permissions
- Verify disk space availability

### Performance Optimization

1. **Use Fast Mode** for maximum speed (no ZIP compression)
2. **Increase concurrent connections** in libtorrent settings
3. **Use SSD storage** for temporary files
4. **Ensure adequate RAM** for large torrent files
5. **Configure firewall** to allow torrent ports (6881-6891)

### Security Considerations

- Files are automatically deleted after 24 hours
- No permanent storage of user data
- Use HTTPS in production
- Consider rate limiting for public deployments
- Regular security updates recommended

## Technical Details

### Architecture

- **Backend**: Python Flask with async support
- **Torrent Engine**: LibTorrent for maximum performance
- **Frontend**: Vanilla JavaScript with responsive CSS
- **File Processing**: Multi-threaded ZIP creation
- **Storage**: Temporary local storage with auto-cleanup

### Dependencies

- **Flask**: Web framework
- **LibTorrent**: Torrent protocol implementation
- **aiohttp**: Async HTTP requests
- **bencode3**: Torrent file parsing
- **Werkzeug**: WSGI utilities

### Browser Support

- Chrome 80+
- Firefox 75+
- Safari 13+
- Edge 80+

## Development

### Project Structure
```
utorrenttozip/
├── app/
│   ├── torrent_parser.py    # Torrent file parsing
│   ├── downloader.py        # Download engine
│   └── zip_packager.py      # ZIP creation
├── templates/
│   └── index.html           # Web interface
├── static/
│   ├── style.css           # Styling
│   └── app.js              # Frontend logic
├── uploads/                 # Temporary torrent files
├── downloads/              # Downloaded content
├── zips/                   # Generated ZIP files
├── main.py                 # Application entry point
├── requirements.txt        # Python dependencies
└── README.md              # This file
```

### Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

This project is open source and available under the MIT License.

## Disclaimer

This application is for legitimate use only. Users are responsible for ensuring they have the right to download and distribute the content of any torrent files they process. The developers are not responsible for any misuse of this software.

---

**Need help?** Check the troubleshooting section or create an issue on the project repository.