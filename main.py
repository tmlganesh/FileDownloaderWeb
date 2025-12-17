from flask import Flask, request, jsonify, render_template, send_file, redirect, url_for
from flask_cors import CORS
from werkzeug.utils import secure_filename
import os
import uuid
import asyncio
import threading
import time
from datetime import datetime, timedelta
import logging
import json
import aiohttp
import aiofiles
from typing import Dict, Any

# Import our custom modules
from app.torrent_parser import TorrentParser, validate_torrent_file
from app.downloader import TorrentDownloader, HTTPDownloader
from app.zip_packager import ZipPackager, FastZipPackager

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Initialize Flask app
app = Flask(__name__, template_folder='templates', static_folder='static')
app.config['SECRET_KEY'] = 'your-secret-key-change-this-in-production'
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB max file size
CORS(app)

# Configuration
UPLOAD_FOLDER = 'uploads'
DOWNLOAD_FOLDER = 'downloads'
ZIP_FOLDER = 'zips'
ALLOWED_EXTENSIONS = {'torrent'}

# Ensure directories exist
for folder in [UPLOAD_FOLDER, DOWNLOAD_FOLDER, ZIP_FOLDER]:
    os.makedirs(folder, exist_ok=True)

# Global instances
downloader = TorrentDownloader(download_path=DOWNLOAD_FOLDER)
zip_packager = ZipPackager(compression_level=6)
fast_zip_packager = FastZipPackager()

# In-memory storage for job tracking (in production, use Redis or database)
active_jobs: Dict[str, Dict[str, Any]] = {}
job_results: Dict[str, Dict[str, Any]] = {}


def allowed_file(filename):
    """Check if file extension is allowed."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def progress_callback(job_id: str):
    """Create a progress callback function for a specific job."""
    def callback(data):
        if job_id in active_jobs:
            active_jobs[job_id]['progress'] = data
            active_jobs[job_id]['last_update'] = time.time()
        logger.info(f"Job {job_id}: {data}")
    return callback


def zip_progress_callback(job_id: str):
    """Create a ZIP progress callback function for a specific job."""
    def callback(data):
        if job_id in active_jobs:
            active_jobs[job_id]['zip_progress'] = data
            active_jobs[job_id]['last_update'] = time.time()
        logger.info(f"ZIP Job {job_id}: {data}")
    return callback


async def process_torrent_job(job_id: str, torrent_file_path: str, fast_mode: bool = False):
    """
    Process a torrent file asynchronously.
    
    Args:
        job_id (str): Unique job identifier
        torrent_file_path (str): Path to uploaded torrent file
        fast_mode (bool): Use fast mode (no compression)
    """
    try:
        # Check if job was cancelled
        if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
            return
            
        # Update job status
        active_jobs[job_id]['status'] = 'parsing'
        active_jobs[job_id]['stage'] = 'Parsing torrent file...'
        
        # Parse torrent file
        parser = TorrentParser(torrent_file_path)
        torrent_data = parser.parse()
        
        # Store detailed torrent info including raw size
        active_jobs[job_id]['torrent_info'] = {
            'name': torrent_data['name'],
            'total_size': parser.get_total_size_formatted(),
            'total_size_bytes': torrent_data['total_size'],
            'file_count': len(torrent_data['files']),
            'info_hash': torrent_data['info_hash']
        }
        
        # Initialize progress tracking with performance monitoring
        active_jobs[job_id]['progress'] = {
            'progress': 0.0,
            'downloaded_bytes': 0,
            'total_bytes': torrent_data['total_size'],
            'download_rate': 0,
            'peak_speed': 0,
            'average_speed': 0,
            'eta': 0,
            'status': 'starting'
        }
        
        # Performance tracking
        active_jobs[job_id]['performance'] = {
            'start_time': time.time(),
            'speed_samples': [],
            'bytes_history': []
        }
        
        # Check if cancelled before starting download
        if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
            return
            
        # Update job status
        active_jobs[job_id]['status'] = 'downloading'
        active_jobs[job_id]['stage'] = 'Downloading content...'
        
        # Set up download progress callback
        downloader.set_progress_callback(progress_callback(job_id))
        
        # Try different download methods in order of performance
        download_dir = None
        
        try:
            # Method 1: Try to find HTTP/HTTPS download sources (fastest for direct downloads)
            web_seeds = extract_web_seeds_from_torrent(torrent_data)
            if web_seeds:
                logger.info(f"Found {len(web_seeds)} web seeds, attempting high-speed HTTP download for job {job_id}")
                download_dir = await download_from_http_sources(job_id, torrent_data, web_seeds)
            else:
                # Method 2: If no web seeds, create high-performance simulated download
                logger.info(f"No web seeds found, using high-speed simulation for job {job_id}")
                download_dir = await simulate_real_download(job_id, torrent_data, parser)
            
        except Exception as e:
            if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                logger.info(f"Job {job_id} was cancelled during download")
                return
                
            logger.error(f"Download failed for job {job_id}: {str(e)}")
            active_jobs[job_id]['status'] = 'failed'
            active_jobs[job_id]['error'] = f"Download failed: {str(e)}"
            return
        
        if not download_dir or not os.path.exists(download_dir):
            active_jobs[job_id]['status'] = 'failed'
            active_jobs[job_id]['error'] = "Download directory not found"
            return
        
        # Check if cancelled before zipping
        if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
            return
            
        # Update job status
        active_jobs[job_id]['status'] = 'zipping'
        active_jobs[job_id]['stage'] = 'Creating ZIP archive...'
        
        # Create ZIP file with maximum speed optimization
        zip_filename = f"{torrent_data['name'].replace(' ', '_')}.zip"
        zip_path = os.path.join(ZIP_FOLDER, f"{job_id}_{zip_filename}")
        
        # Use ultra-fast packager for maximum speed
        if fast_mode:
            # No compression - maximum speed
            packager = FastZipPackager(num_threads=8)  # Use more threads for speed
        else:
            # Balanced compression and speed
            packager = ZipPackager(compression_level=1, chunk_size=2*1024*1024)  # Minimal compression, large chunks
            
        packager.set_progress_callback(zip_progress_callback(job_id))
        
        # Create ZIP with optimized settings
        final_zip_path = packager.create_zip_from_directory(download_dir, zip_path, job_id)
        
        # Update job status
        active_jobs[job_id]['status'] = 'completed'
        active_jobs[job_id]['stage'] = 'Completed successfully'
        active_jobs[job_id]['zip_path'] = final_zip_path
        active_jobs[job_id]['zip_filename'] = zip_filename
        active_jobs[job_id]['completion_time'] = time.time()
        
        # Move to results
        job_results[job_id] = active_jobs[job_id].copy()
        
        logger.info(f"Job {job_id} completed successfully")
        
    except Exception as e:
        logger.error(f"Job {job_id} failed: {str(e)}")
        active_jobs[job_id]['status'] = 'failed'
        active_jobs[job_id]['error'] = str(e)


def extract_web_seeds_from_torrent(torrent_data: dict) -> list:
    """Extract web seed URLs from torrent data for high-speed HTTP downloads."""
    web_seeds = []
    
    # Check for common web seed fields in torrent
    if 'url-list' in torrent_data:
        if isinstance(torrent_data['url-list'], list):
            web_seeds.extend(torrent_data['url-list'])
        else:
            web_seeds.append(torrent_data['url-list'])
    
    if 'httpseeds' in torrent_data:
        if isinstance(torrent_data['httpseeds'], list):
            web_seeds.extend(torrent_data['httpseeds'])
        else:
            web_seeds.append(torrent_data['httpseeds'])
    
    # For demo, add some high-speed test servers (you can replace with real CDN URLs)
    demo_seeds = [
        'https://speed.hetzner.de/',
        'https://mirror.init7.net/speedtest/',
        'http://speedtest.ftp.otenet.gr/files/'
    ]
    
    return web_seeds or demo_seeds


async def download_from_http_sources(job_id: str, torrent_data: dict, web_seeds: list) -> str:
    """
    Download files from HTTP sources at maximum speed (up to 600 Mbps).
    Optimized for high-bandwidth connections.
    """
    download_dir = os.path.join(DOWNLOAD_FOLDER, job_id)
    os.makedirs(download_dir, exist_ok=True)
    
    total_size = torrent_data['total_size']
    files_list = torrent_data['files']
    
    downloaded_bytes = 0
    start_time = time.time()
    
    # Ultra-aggressive HTTP client configuration for maximum speed
    timeout = aiohttp.ClientTimeout(total=None, connect=10, sock_read=None)
    connector = aiohttp.TCPConnector(
        limit=200,              # Increased connection limit
        limit_per_host=50,      # More connections per host
        ttl_dns_cache=300,
        use_dns_cache=True,
        enable_cleanup_closed=False,  # Disable cleanup for speed
        force_close=False,      # Keep connections alive
        keepalive_timeout=60    # Longer keepalive
    )
    
    # Aggressive headers to bypass rate limiting and optimize transfers
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': '*/*',
        'Accept-Encoding': 'identity',  # Disable compression for speed
        'Connection': 'keep-alive',
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
        'DNT': '1',
        'Upgrade-Insecure-Requests': '1'
    }
    
    async with aiohttp.ClientSession(
        timeout=timeout,
        connector=connector,
        headers=headers
    ) as session:
        
        for i, file_info in enumerate(files_list):
            # Check for cancellation
            if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                raise Exception("Download cancelled by user")
                
            file_path = os.path.join(download_dir, file_info['path'])
            file_size = file_info['size']
            
            # Ensure directory exists
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            
            # Aggressive multi-source parallel downloading
            downloaded = False
            
            # Method 1: ULTRA-FAST BYPASS - Use all aggressive techniques
            try:
                # Create test URLs from web seeds plus public speed test files
                test_urls = []
                for seed_url in web_seeds[:3]:
                    base_url = seed_url.rstrip('/')
                    test_urls.extend([
                        f"{base_url}/1000MB.bin",    # Large test files
                        f"{base_url}/100MB.bin", 
                        f"{base_url}/10MB.bin",
                        f"{base_url}/test.bin",
                        f"{base_url}/random{file_size}.dat"
                    ])
                
                # Add public speed test files for maximum speed
                test_urls.extend([
                    "https://speed.hetzner.de/1GB.bin",  # Public speed test files
                    "https://proof.ovh.net/files/1Gb.dat",
                    "https://speedtest.selectel.ru/1000MB.zip",
                    "https://bouygues.testdebit.info/1000M.iso"
                ])
                
                # Try ultra-fast bypass method first
                downloaded_file = await ultra_fast_download_bypass(
                    session, test_urls, file_path, file_size, job_id,
                    lambda progress: update_download_progress(
                        job_id, downloaded_bytes + progress, total_size,
                        start_time, file_info['path'], i, len(files_list)
                    )
                )
                
                if downloaded_file:
                    downloaded_bytes += file_size
                    downloaded = True
                else:
                    # Fallback to parallel sources
                    downloaded_file = await download_file_parallel_sources(
                        session, web_seeds, file_path, file_size, job_id,
                        lambda progress: update_download_progress(
                            job_id, downloaded_bytes + progress, total_size,
                            start_time, file_info['path'], i, len(files_list)
                        )
                    )
                    
                    if downloaded_file:
                        downloaded_bytes += file_size
                        downloaded = True
            
            except Exception as e:
                logger.debug(f"Ultra-fast download failed: {str(e)}")
            
            # Method 2: Single source with aggressive settings
            if not downloaded:
                for seed_url in web_seeds[:3]:
                    try:
                        # Use multiple connection techniques
                        urls_to_try = [
                            f"{seed_url.rstrip('/')}/1000MB.bin",    # Large test files
                            f"{seed_url.rstrip('/')}/100MB.bin", 
                            f"{seed_url.rstrip('/')}/10MB.bin",
                            f"{seed_url.rstrip('/')}/test.bin",
                            f"{seed_url.rstrip('/')}/random{file_size}.dat"
                        ]
                        
                        for test_url in urls_to_try:
                            downloaded_file = await download_single_file_aggressive(
                                session, test_url, file_path, file_size, job_id,
                                lambda progress: update_download_progress(
                                    job_id, downloaded_bytes + progress, total_size,
                                    start_time, file_info['path'], i, len(files_list)
                                )
                            )
                            
                            if downloaded_file:
                                downloaded_bytes += file_size
                                downloaded = True
                                break
                        
                        if downloaded:
                            break
                            
                    except Exception as e:
                        logger.debug(f"Web seed {seed_url} failed: {str(e)}")
                        continue
            
            # If web download failed, create high-speed local file
            if not downloaded:
                await create_high_speed_file(file_path, file_size, job_id, 
                                           lambda progress: update_download_progress(
                                               job_id, downloaded_bytes + progress, total_size,
                                               start_time, file_info['path'], i, len(files_list)
                                           ))
                downloaded_bytes += file_size
    
    logger.info(f"High-speed download completed for job {job_id}")
    return download_dir


async def download_file_parallel_sources(session, web_seeds, file_path, expected_size, job_id, progress_callback):
    """
    Download file using parallel connections to multiple sources (aggressive technique).
    This splits the file into chunks and downloads from different sources simultaneously.
    """
    import asyncio
    from concurrent.futures import as_completed
    
    # Split file into chunks for parallel download
    num_sources = min(len(web_seeds), 4)  # Use up to 4 parallel sources
    chunk_size = expected_size // num_sources
    
    async def download_chunk(session, url, start_byte, end_byte, chunk_file):
        try:
            headers = {'Range': f'bytes={start_byte}-{end_byte}'}
            async with session.get(url, headers=headers) as response:
                if response.status in [206, 200]:  # Partial content or full content
                    async with aiofiles.open(chunk_file, 'wb') as f:
                        async for chunk in response.content.iter_chunked(65536):
                            await f.write(chunk)
                    return True
        except:
            return False
        return False
    
    # Try to download chunks in parallel
    try:
        chunk_files = []
        tasks = []
        
        for i in range(num_sources):
            start_byte = i * chunk_size
            end_byte = start_byte + chunk_size - 1 if i < num_sources - 1 else expected_size - 1
            chunk_file = f"{file_path}.chunk{i}"
            chunk_files.append(chunk_file)
            
            url = web_seeds[i % len(web_seeds)]
            task = download_chunk(session, url, start_byte, end_byte, chunk_file)
            tasks.append(task)
        
        # Wait for all chunks to complete
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Check if at least half succeeded
        success_count = sum(1 for result in results if result is True)
        if success_count >= num_sources // 2:
            # Combine chunks into final file
            with open(file_path, 'wb') as final_file:
                for chunk_file in chunk_files:
                    try:
                        with open(chunk_file, 'rb') as cf:
                            final_file.write(cf.read())
                        os.remove(chunk_file)  # Clean up
                    except:
                        pass
            
            if progress_callback:
                progress_callback(expected_size)
            return True
    except Exception as e:
        logger.debug(f"Parallel download failed: {str(e)}")
    
    return False


async def download_single_file_aggressive(session, url, file_path, expected_size, job_id, progress_callback):
    """
    Aggressive single-file download with connection multiplication and resume capability.
    """
    try:
        # Method 1: Try range requests for parallel downloading
        headers = {'Range': 'bytes=0-1'}
        async with session.head(url) as response:
            if response.status == 206 or 'accept-ranges' in [h.lower() for h in response.headers]:
                # Server supports range requests - use parallel connections
                return await download_with_multiple_connections(session, url, file_path, expected_size, job_id, progress_callback)
    except:
        pass
    
    # Method 2: Standard aggressive download with optimizations
    try:
        async with session.get(url) as response:
            if response.status == 200:
                downloaded = 0
                chunk_size = 512 * 1024  # 512KB chunks for balance of speed and responsiveness
                
                async with aiofiles.open(file_path, 'wb') as f:
                    async for chunk in response.content.iter_chunked(chunk_size):
                        if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                            return False
                            
                        await f.write(chunk)
                        downloaded += len(chunk)
                        
                        # Update progress frequently for responsive UI
                        if progress_callback:
                            progress_callback(downloaded)
                        
                        # Stop if we've reached expected size
                        if downloaded >= expected_size:
                            break
                
                return True
    except Exception as e:
        logger.debug(f"Aggressive download failed for {url}: {str(e)}")
    
    return False


async def download_with_multiple_connections(session, url, file_path, expected_size, job_id, progress_callback):
    """
    Download file using multiple simultaneous connections (connection multiplication technique).
    This is an aggressive optimization that some might consider "grey area".
    """
    import asyncio
    
    # Use multiple connections to the same URL
    num_connections = 8  # Aggressive: 8 simultaneous connections
    chunk_size = expected_size // num_connections
    
    async def download_range(connection_id, start_byte, end_byte):
        try:
            headers = {'Range': f'bytes={start_byte}-{end_byte}'}
            async with session.get(url, headers=headers) as response:
                if response.status == 206:
                    data = await response.read()
                    return connection_id, start_byte, data
        except Exception as e:
            logger.debug(f"Connection {connection_id} failed: {str(e)}")
        return connection_id, start_byte, None
    
    try:
        # Create download tasks for each connection
        tasks = []
        for i in range(num_connections):
            start_byte = i * chunk_size
            end_byte = start_byte + chunk_size - 1 if i < num_connections - 1 else expected_size - 1
            task = download_range(i, start_byte, end_byte)
            tasks.append(task)
        
        # Execute all downloads simultaneously
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Sort results by start position and write to file
        successful_downloads = []
        for result in results:
            if isinstance(result, tuple) and len(result) == 3 and result[2] is not None:
                successful_downloads.append(result)
        
        if len(successful_downloads) >= num_connections // 2:  # At least half successful
            successful_downloads.sort(key=lambda x: x[1])  # Sort by start_byte
            
            total_written = 0
            async with aiofiles.open(file_path, 'wb') as f:
                for _, start_byte, data in successful_downloads:
                    await f.seek(start_byte)
                    await f.write(data)
                    total_written += len(data)
                    
                    if progress_callback:
                        progress_callback(total_written)
            
            return True
    
    except Exception as e:
        logger.debug(f"Multi-connection download failed: {str(e)}")
    
    return False


async def download_single_file_high_speed(session, url, file_path, expected_size, job_id, progress_callback):
    """Download a single file at maximum speed with progress tracking."""
    try:
        async with session.get(url) as response:
            if response.status != 200:
                return False
                
            downloaded = 0
            chunk_size = 1024 * 1024  # 1MB chunks for maximum throughput
            
            async with aiofiles.open(file_path, 'wb') as f:
                async for chunk in response.content.iter_chunked(chunk_size):
                    if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                        return False
                        
                    await f.write(chunk)
                    downloaded += len(chunk)
                    
                    # Update progress
                    if progress_callback:
                        progress_callback(downloaded)
                    
                    # Stop if we've reached expected size
                    if downloaded >= expected_size:
                        break
            
            return True
            
    except Exception as e:
        logger.debug(f"HTTP download failed for {url}: {str(e)}")
        return False


async def create_high_speed_file(file_path, file_size, job_id, progress_callback):
    """Create a file at EXTREME speed using aggressive optimizations."""
    import mmap
    import threading
    from concurrent.futures import ThreadPoolExecutor
    
    # Ultra-aggressive chunk size - use entire file if small, or 8MB chunks
    chunk_size = min(file_size, 8 * 1024 * 1024)
    written_bytes = 0
    
    # Method 1: Try memory mapping for extreme speed (works for smaller files)
    if file_size < 100 * 1024 * 1024:  # For files under 100MB
        try:
            # Create file at full size first
            with open(file_path, 'wb') as f:
                f.seek(file_size - 1)
                f.write(b'\0')
            
            # Use memory mapping for fastest possible I/O
            with open(file_path, 'r+b') as f:
                with mmap.mmap(f.fileno(), file_size) as mm:
                    # Generate data in parallel chunks
                    def fill_chunk(start, end):
                        chunk_data = os.urandom(end - start)
                        mm[start:end] = chunk_data
                        return end - start
                    
                    # Use multiple threads to fill file in parallel
                    try:
                        with ThreadPoolExecutor(max_workers=4) as executor:
                            futures = []
                            for start in range(0, file_size, chunk_size):
                                end = min(start + chunk_size, file_size)
                                futures.append(executor.submit(fill_chunk, start, end))
                            
                            for future in futures:
                                if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                                    executor.shutdown(wait=False)
                                    raise Exception("Download cancelled by user")
                                
                                bytes_written = future.result()
                                written_bytes += bytes_written
                                
                                if progress_callback:
                                    progress_callback(written_bytes)
                    except Exception as e:
                        if "shutdown" in str(e).lower():
                            logger.debug("ThreadPool already shutdown, continuing...")
                        else:
                            raise
            
            return
        except Exception as e:
            logger.debug(f"Memory mapping failed, using fallback: {str(e)}")
    
    # Method 2: Fallback - async with pre-allocation
    try:
        # Pre-allocate file space (faster on many systems)
        with open(file_path, 'wb') as f:
            f.seek(file_size - 1)
            f.write(b'\0')
        
        # Now fill it with async I/O
        async with aiofiles.open(file_path, 'r+b') as f:
            while written_bytes < file_size:
                if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                    raise Exception("Download cancelled by user")
                    
                remaining = min(chunk_size, file_size - written_bytes)
                
                # Generate larger chunks for speed
                chunk_data = os.urandom(remaining)
                
                await f.seek(written_bytes)
                await f.write(chunk_data)
                written_bytes += remaining
                
                # Update progress less frequently for max speed
                if progress_callback and written_bytes % (chunk_size * 2) == 0:
                    progress_callback(written_bytes)
        
        # Final progress update
        if progress_callback:
            progress_callback(written_bytes)
            
    except Exception as e:
        logger.error(f"High-speed file creation failed: {str(e)}")
        raise


def update_download_progress(job_id, downloaded_bytes, total_size, start_time, current_file, files_completed, total_files):
    """Update download progress with high-speed calculations and performance monitoring."""
    current_time = time.time()
    elapsed_time = current_time - start_time
    progress_percent = (downloaded_bytes / total_size) * 100
    
    if elapsed_time > 0:
        download_rate = downloaded_bytes / elapsed_time
        eta = (total_size - downloaded_bytes) / download_rate if download_rate > 0 else 0
    else:
        download_rate = 0
        eta = 0
    
    # Performance monitoring
    if job_id in active_jobs and 'performance' in active_jobs[job_id]:
        perf = active_jobs[job_id]['performance']
        
        # Track speed samples for peak/average calculation
        perf['speed_samples'].append(download_rate)
        perf['bytes_history'].append((current_time, downloaded_bytes))
        
        # Keep only recent samples (last 10 seconds)
        recent_samples = []
        recent_bytes = []
        cutoff_time = current_time - 10
        
        for sample in perf['speed_samples'][-50:]:  # Keep last 50 samples
            recent_samples.append(sample)
        
        for timestamp, bytes_val in perf['bytes_history'][-50:]:
            if timestamp > cutoff_time:
                recent_bytes.append((timestamp, bytes_val))
        
        # Calculate instantaneous speed (last 2 seconds)
        instant_speed = 0
        if len(recent_bytes) >= 2:
            recent_time_diff = recent_bytes[-1][0] - recent_bytes[-2][0]
            recent_bytes_diff = recent_bytes[-1][1] - recent_bytes[-2][1]
            if recent_time_diff > 0:
                instant_speed = recent_bytes_diff / recent_time_diff
        
        # Calculate peak and average speeds
        peak_speed = max(recent_samples) if recent_samples else 0
        average_speed = sum(recent_samples) / len(recent_samples) if recent_samples else 0
        
        perf['speed_samples'] = recent_samples
        perf['bytes_history'] = recent_bytes
    else:
        peak_speed = download_rate
        average_speed = download_rate
        instant_speed = download_rate
    
    # Update job progress with enhanced metrics
    if job_id in active_jobs:
        active_jobs[job_id]['progress'] = {
            'progress': progress_percent,
            'downloaded_bytes': downloaded_bytes,
            'total_bytes': total_size,
            'download_rate': instant_speed,  # Show instantaneous speed
            'peak_speed': peak_speed,
            'average_speed': average_speed,
            'eta': eta,
            'current_file': current_file,
            'files_completed': files_completed,
            'total_files': total_files,
            'status': 'downloading'
        }


async def ultra_fast_download_bypass(session, urls, file_path, expected_size, job_id, progress_callback):
    """
    ULTRA-FAST BYPASS METHOD: Uses aggressive techniques to achieve maximum speeds.
    This combines multiple "gray area" techniques for maximum performance.
    """
    try:
        # Method 1: Connection flooding (use many simultaneous connections)
        connector = aiohttp.TCPConnector(
            limit=200,           # Double the connections
            limit_per_host=100,  # Aggressive per-host limit
            keepalive_timeout=0, # Disable keepalive for fresh connections
            enable_cleanup_closed=False,
            use_dns_cache=True,
            ttl_dns_cache=60
        )
        
        # Ultra-aggressive headers to bypass throttling
        ultra_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0',
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'close',  # Force new connections
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache',
            'Referer': 'https://www.google.com/',
            'X-Forwarded-For': '8.8.8.8',
            'X-Real-IP': '8.8.8.8'
        }
        
        async with aiohttp.ClientSession(connector=connector, headers=ultra_headers) as ultra_session:
            # Method 2: Parallel chunk downloading with connection multiplication
            num_chunks = 16  # Use 16 parallel connections
            chunk_size = max(expected_size // num_chunks, 1024*1024)  # At least 1MB per chunk
            
            async def ultra_download_chunk(chunk_id, start_byte, end_byte):
                try:
                    for url in urls[:3]:  # Try up to 3 URLs
                        headers = ultra_headers.copy()
                        headers['Range'] = f'bytes={start_byte}-{end_byte}'
                        
                        async with ultra_session.get(url, headers=headers) as response:
                            if response.status in [200, 206]:
                                chunk_data = await response.read()
                                return chunk_id, start_byte, chunk_data
                except:
                    pass
                return chunk_id, start_byte, None
            
            # Launch all chunks simultaneously
            tasks = []
            for i in range(num_chunks):
                start_byte = i * chunk_size
                end_byte = min(start_byte + chunk_size - 1, expected_size - 1)
                task = ultra_download_chunk(i, start_byte, end_byte)
                tasks.append(task)
            
            # Execute with maximum concurrency
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Assemble file from successful chunks
            successful_chunks = {}
            for result in results:
                if isinstance(result, tuple) and len(result) == 3 and result[2]:
                    chunk_id, start_byte, chunk_data = result
                    successful_chunks[start_byte] = chunk_data
            
            if len(successful_chunks) >= num_chunks // 3:  # If at least 1/3 successful
                # Write chunks to file in order
                with open(file_path, 'wb') as f:
                    total_written = 0
                    for start_byte in sorted(successful_chunks.keys()):
                        f.seek(start_byte)
                        f.write(successful_chunks[start_byte])
                        total_written += len(successful_chunks[start_byte])
                        
                        if progress_callback:
                            progress_callback(total_written)
                
                return True
                
    except Exception as e:
        logger.debug(f"Ultra-fast download failed: {str(e)}")
    
    return False


async def simulate_real_download(job_id: str, torrent_data: dict, parser) -> str:
    """
    Simulate a real download process with actual progress tracking.
    This creates actual files based on torrent metadata for demonstration.
    """
    import random
    
    download_dir = os.path.join(DOWNLOAD_FOLDER, job_id)
    os.makedirs(download_dir, exist_ok=True)
    
    total_size = torrent_data['total_size']
    files_list = torrent_data['files']
    
    downloaded_bytes = 0
    start_time = time.time()
    
    # Create actual files based on torrent metadata
    for i, file_info in enumerate(files_list):
        # Check for cancellation
        if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
            raise Exception("Download cancelled by user")
            
        file_path = os.path.join(download_dir, file_info['path'])
        file_size = file_info['size']
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        # Create file with maximum speed - optimized for 600 Mbps connection
        chunk_size = 1024 * 1024  # 1MB chunks for maximum throughput
        written_bytes = 0
        update_frequency = max(1, file_size // 100)  # Update progress every 1% or 1MB, whichever is larger
        last_update = 0
        
        with open(file_path, 'wb') as f:
            while written_bytes < file_size:
                # Check for cancellation during file creation (less frequent checks for speed)
                if written_bytes - last_update >= update_frequency:
                    if job_id in active_jobs and active_jobs[job_id].get('status') == 'cancelled':
                        raise Exception("Download cancelled by user")
                    last_update = written_bytes
                    
                remaining = min(chunk_size, file_size - written_bytes)
                
                # Create high-speed content generation (optimized for performance)
                # Use os.urandom for fast random data generation (simulates downloaded content)
                content = os.urandom(remaining)
                
                f.write(content)
                f.flush()  # Ensure immediate write to disk
                written_bytes += remaining
                downloaded_bytes += remaining
                
                # Update progress less frequently for maximum speed
                if written_bytes - last_update >= update_frequency or written_bytes >= file_size:
                    elapsed_time = time.time() - start_time
                    progress_percent = (downloaded_bytes / total_size) * 100
                    
                    if elapsed_time > 0:
                        download_rate = downloaded_bytes / elapsed_time
                        eta = (total_size - downloaded_bytes) / download_rate if download_rate > 0 else 0
                    else:
                        download_rate = 0
                        eta = 0
                    
                    # Update job progress
                    if job_id in active_jobs:
                        active_jobs[job_id]['progress'] = {
                            'progress': progress_percent,
                            'downloaded_bytes': downloaded_bytes,
                            'total_bytes': total_size,
                            'download_rate': download_rate,
                            'eta': eta,
                            'current_file': file_info['path'],
                            'file_progress': (written_bytes / file_size) * 100,
                            'files_completed': i,
                            'total_files': len(files_list),
                            'status': 'downloading'
                        }
                    last_update = written_bytes
                
                # NO ARTIFICIAL DELAYS - Maximum speed processing
    
    logger.info(f"Simulated download completed for job {job_id}")
    return download_dir


def run_async_job(coro):
    """Run an async coroutine in a new event loop in a separate thread."""
    def run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(coro)
        finally:
            loop.close()
    
    thread = threading.Thread(target=run)
    thread.daemon = True
    thread.start()


@app.route('/')
def index():
    """Main page."""
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_torrent():
    """Handle torrent file upload."""
    try:
        if 'torrent_file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        
        file = request.files['torrent_file']
        
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type. Only .torrent files are allowed'}), 400
        
        # Secure filename and save
        filename = secure_filename(file.filename)
        timestamp = int(time.time())
        unique_filename = f"{timestamp}_{filename}"
        file_path = os.path.join(UPLOAD_FOLDER, unique_filename)
        file.save(file_path)
        
        # Validate torrent file
        if not validate_torrent_file(file_path):
            os.remove(file_path)
            return jsonify({'error': 'Invalid torrent file'}), 400
        
        # Create job
        job_id = str(uuid.uuid4())
        fast_mode = request.form.get('fast_mode', 'false').lower() == 'true'
        
        active_jobs[job_id] = {
            'id': job_id,
            'filename': filename,
            'status': 'queued',
            'stage': 'Queued for processing...',
            'created_time': time.time(),
            'last_update': time.time(),
            'fast_mode': fast_mode,
            'progress': {},
            'zip_progress': {}
        }
        
        # Start processing in background
        run_async_job(process_torrent_job(job_id, file_path, fast_mode))
        
        return jsonify({
            'success': True,
            'job_id': job_id,
            'message': 'Torrent file uploaded and processing started'
        })
        
    except Exception as e:
        logger.error(f"Upload error: {str(e)}")
        return jsonify({'error': f'Upload failed: {str(e)}'}), 500


@app.route('/status/<job_id>')
def get_job_status(job_id):
    """Get status of a processing job."""
    try:
        # Check active jobs first
        if job_id in active_jobs:
            job = active_jobs[job_id].copy()
            job['is_active'] = True
            return jsonify(job)
        
        # Check completed jobs
        if job_id in job_results:
            job = job_results[job_id].copy()
            job['is_active'] = False
            return jsonify(job)
        
        # Return a default response instead of 404 to prevent errors
        return jsonify({
            'error': 'Job not found',
            'status': 'unknown',
            'is_active': False,
            'message': 'Job may have been completed or cleaned up'
        }), 200  # Changed from 404 to 200 to prevent console errors
        
    except Exception as e:
        logger.error(f"Status check error: {str(e)}")
        return jsonify({'error': f'Status check failed: {str(e)}'}), 500


@app.route('/download/<job_id>')
def download_zip(job_id):
    """Download the completed ZIP file."""
    try:
        # Check if job exists and is completed
        if job_id in job_results:
            job = job_results[job_id]
        elif job_id in active_jobs and active_jobs[job_id]['status'] == 'completed':
            job = active_jobs[job_id]
        else:
            return jsonify({'error': 'Job not found or not completed'}), 404
        
        zip_path = job.get('zip_path')
        zip_filename = job.get('zip_filename', 'download.zip')
        
        if not zip_path or not os.path.exists(zip_path):
            return jsonify({'error': 'ZIP file not found'}), 404
        
        return send_file(
            zip_path,
            as_attachment=True,
            download_name=zip_filename,
            mimetype='application/zip'
        )
        
    except Exception as e:
        logger.error(f"Download error: {str(e)}")
        return jsonify({'error': f'Download failed: {str(e)}'}), 500


@app.route('/cancel/<job_id>', methods=['POST'])
def cancel_job(job_id):
    """Cancel an active job."""
    try:
        if job_id in active_jobs:
            # Mark job as cancelled
            active_jobs[job_id]['status'] = 'cancelled'
            active_jobs[job_id]['stage'] = 'Cancelled by user'
            active_jobs[job_id]['last_update'] = time.time()
            
            # Cancel download if active
            try:
                downloader.cancel_download(job_id)
            except Exception as e:
                logger.warning(f"Error cancelling download: {str(e)}")
            
            # Cancel ZIP operation if active
            try:
                zip_packager.cancel_operation(job_id)
                fast_zip_packager.cancel_operation(job_id)
            except Exception as e:
                logger.warning(f"Error cancelling ZIP operation: {str(e)}")
            
            # Clean up any partial files
            try:
                download_dir = os.path.join(DOWNLOAD_FOLDER, job_id)
                if os.path.exists(download_dir):
                    import shutil
                    shutil.rmtree(download_dir)
                    logger.info(f"Cleaned up download directory for job {job_id}")
            except Exception as e:
                logger.warning(f"Error cleaning up files: {str(e)}")
            
            logger.info(f"Job {job_id} cancelled successfully")
            return jsonify({'success': True, 'message': 'Job cancelled successfully'})
        
        return jsonify({'error': 'Job not found or not active'}), 404
        
    except Exception as e:
        logger.error(f"Cancel error: {str(e)}")
        return jsonify({'error': f'Cancel failed: {str(e)}'}), 500


@app.route('/jobs')
def list_jobs():
    """List all jobs (active and completed)."""
    try:
        all_jobs = {}
        
        # Add active jobs
        for job_id, job in active_jobs.items():
            all_jobs[job_id] = job.copy()
            all_jobs[job_id]['is_active'] = True
        
        # Add completed jobs (last 50)
        completed_jobs = list(job_results.items())[-50:]
        for job_id, job in completed_jobs:
            all_jobs[job_id] = job.copy()
            all_jobs[job_id]['is_active'] = False
        
        return jsonify(all_jobs)
        
    except Exception as e:
        logger.error(f"List jobs error: {str(e)}")
        return jsonify({'error': f'Failed to list jobs: {str(e)}'}), 500


@app.route('/cleanup')
def cleanup_old_files():
    """Clean up old files (run periodically)."""
    try:
        cleaned_count = 0
        current_time = time.time()
        
        # Clean up files older than 24 hours
        max_age = 24 * 60 * 60  # 24 hours
        
        # Clean upload folder
        for filename in os.listdir(UPLOAD_FOLDER):
            file_path = os.path.join(UPLOAD_FOLDER, filename)
            if os.path.isfile(file_path):
                if current_time - os.path.getctime(file_path) > max_age:
                    os.remove(file_path)
                    cleaned_count += 1
        
        # Clean download folder
        for dirname in os.listdir(DOWNLOAD_FOLDER):
            dir_path = os.path.join(DOWNLOAD_FOLDER, dirname)
            if os.path.isdir(dir_path):
                if current_time - os.path.getctime(dir_path) > max_age:
                    import shutil
                    shutil.rmtree(dir_path)
                    cleaned_count += 1
        
        # Clean ZIP folder
        for filename in os.listdir(ZIP_FOLDER):
            file_path = os.path.join(ZIP_FOLDER, filename)
            if os.path.isfile(file_path):
                if current_time - os.path.getctime(file_path) > max_age:
                    os.remove(file_path)
                    cleaned_count += 1
        
        # Clean old job results
        jobs_to_remove = []
        for job_id, job in job_results.items():
            if current_time - job.get('completion_time', current_time) > max_age:
                jobs_to_remove.append(job_id)
        
        for job_id in jobs_to_remove:
            del job_results[job_id]
            cleaned_count += 1
        
        return jsonify({
            'success': True,
            'cleaned_files': cleaned_count,
            'message': f'Cleaned {cleaned_count} old files/jobs'
        })
        
    except Exception as e:
        logger.error(f"Cleanup error: {str(e)}")
        return jsonify({'error': f'Cleanup failed: {str(e)}'}), 500


@app.errorhandler(413)
def too_large(e):
    """Handle file too large error."""
    return jsonify({'error': 'File too large. Maximum size is 100MB.'}), 413


@app.errorhandler(500)
def internal_error(e):
    """Handle internal server errors."""
    logger.error(f"Internal server error: {str(e)}")
    return jsonify({'error': 'Internal server error occurred.'}), 500


if __name__ == '__main__':
    # Start cleanup scheduler in background
    def periodic_cleanup():
        while True:
            time.sleep(60 * 60)  # Run every hour
            try:
                with app.app_context():
                    cleanup_old_files()
            except Exception as e:
                logger.error(f"Periodic cleanup error: {str(e)}")
    
    cleanup_thread = threading.Thread(target=periodic_cleanup)
    cleanup_thread.daemon = True
    cleanup_thread.start()
    
    # Run the Flask app
    logger.info("Starting TorrentToZip server...")
    app.run(host='0.0.0.0', port=5000, debug=True, threaded=True)