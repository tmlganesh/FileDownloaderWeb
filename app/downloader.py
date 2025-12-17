import asyncio
import aiohttp
import os
import time
import threading
try:
    import libtorrent as lt
    LIBTORRENT_AVAILABLE = True
except ImportError:
    LIBTORRENT_AVAILABLE = False
    print("Warning: LibTorrent not available. Only HTTP downloads will work.")
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Callable, Optional
import urllib.parse
import requests
from urllib.parse import urljoin, urlparse
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TorrentDownloader:
    """
    Advanced torrent downloader that can fetch content using multiple methods.
    """
    
    def __init__(self, download_path: str = "./downloads"):
        """
        Initialize the downloader.
        
        Args:
            download_path (str): Directory to save downloaded files
        """
        self.download_path = download_path
        self.session = None
        self.progress_callback = None
        self.active_downloads = {}
        
        # Ensure download directory exists
        os.makedirs(self.download_path, exist_ok=True)
        
        # LibTorrent session settings for maximum speed (if available)
        if LIBTORRENT_AVAILABLE:
            self.lt_session = lt.session()
            self.lt_session.listen_on(6881, 6891)
        else:
            self.lt_session = None
        
        # Configure for maximum download speed (if libtorrent is available)
        if LIBTORRENT_AVAILABLE and self.lt_session:
            settings = {
                'user_agent': 'TorrentToZip/1.0',
                'listen_interfaces': '0.0.0.0:6881',
                'enable_outgoing_utp': True,
                'enable_incoming_utp': True,
                'enable_outgoing_tcp': True,
                'enable_incoming_tcp': True,
                'prefer_rc4': False,
                'max_retry_port_bind': 10,
                'alert_queue_size': 32768,
                'max_allowed_in_request_queue': 2048,
                'max_out_request_queue': 2048,
                'whole_pieces_threshold': 20,
                'peer_timeout': 120,
                'urlseed_timeout': 20,
                'urlseed_pipeline_size': 5,
                'urlseed_wait_retry': 30,
                'file_pool_size': 40,
                'allow_multiple_connections_per_ip': True,
                'max_failcount': 3,
                'sessions_limit': 200,
                'connections_limit': 200,
                'strict_end_game_mode': True,
                'broadcast_lsd': True,
                'enable_lsd': True,
                'enable_natpmp': True,
                'enable_upnp': True,
                'rate_limit_utp': True,
                'rate_limit_tcp': True,
                'mixed_mode_algorithm': 0,
                'connection_speed': 500,
                'increase_est_reciprocation_rate': 15,
                'decrease_est_reciprocation_rate': 3,
                'incoming_starts_queued_torrents': True,
                'report_true_downloaded': True,
                'strict_super_seeding': False,
                'seeding_piece_quota': 20
            }
            
            self.lt_session.apply_settings(settings)
        
    def set_progress_callback(self, callback: Callable[[dict], None]):
        """
        Set a callback function to receive progress updates.
        
        Args:
            callback: Function that receives progress dictionary
        """
        self.progress_callback = callback
    
    async def download_torrent_libtorrent(self, torrent_path: str, download_id: str) -> str:
        """
        Download torrent using libtorrent (fastest method).
        
        Args:
            torrent_path (str): Path to the torrent file
            download_id (str): Unique identifier for this download
            
        Returns:
            str: Path to downloaded content directory
        """
        if not LIBTORRENT_AVAILABLE:
            raise Exception("LibTorrent is not available. Please install python-libtorrent or use web seed downloads.")
        
        try:
            # Create torrent info
            torrent_info = lt.torrent_info(torrent_path)
            
            # Create download directory
            download_dir = os.path.join(self.download_path, download_id)
            os.makedirs(download_dir, exist_ok=True)
            
            # Add torrent to session
            params = {
                'ti': torrent_info,
                'save_path': download_dir,
                'storage_mode': lt.storage_mode_t.storage_mode_sparse,
                'paused': False,
                'auto_managed': True,
                'duplicate_is_error': True
            }
            
            handle = self.lt_session.add_torrent(params)
            
            # Store active download
            self.active_downloads[download_id] = {
                'handle': handle,
                'start_time': time.time(),
                'total_size': torrent_info.total_size()
            }
            
            logger.info(f"Started downloading: {torrent_info.name()}")
            
            # Monitor download progress
            while not handle.is_seed():
                status = handle.status()
                
                if self.progress_callback:
                    progress_data = {
                        'download_id': download_id,
                        'progress': status.progress * 100,
                        'download_rate': status.download_rate,
                        'upload_rate': status.upload_rate,
                        'num_peers': status.num_peers,
                        'num_seeds': status.num_seeds,
                        'state': str(status.state),
                        'downloaded': status.total_done,
                        'total_size': torrent_info.total_size(),
                        'eta': self._calculate_eta(status)
                    }
                    self.progress_callback(progress_data)
                
                # Check for errors
                if status.error:
                    raise Exception(f"Download error: {status.error}")
                
                # Wait before next update
                await asyncio.sleep(1)
            
            logger.info(f"Download completed: {torrent_info.name()}")
            return download_dir
            
        except Exception as e:
            logger.error(f"LibTorrent download failed: {str(e)}")
            raise
        finally:
            # Clean up
            if download_id in self.active_downloads:
                del self.active_downloads[download_id]
    
    async def download_from_web_seeds(self, torrent_info: dict, download_id: str) -> str:
        """
        Download files from web seeds/HTTP sources if available.
        
        Args:
            torrent_info (dict): Parsed torrent information
            download_id (str): Unique identifier for this download
            
        Returns:
            str: Path to downloaded content directory
        """
        download_dir = os.path.join(self.download_path, download_id)
        os.makedirs(download_dir, exist_ok=True)
        
        # Try to find HTTP/HTTPS sources
        web_seeds = self._extract_web_seeds(torrent_info)
        
        if not web_seeds:
            raise Exception("No web seeds found for HTTP download")
        
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=None),
            connector=aiohttp.TCPConnector(limit=100, limit_per_host=20)
        ) as session:
            
            tasks = []
            for file_info in torrent_info['files']:
                for web_seed in web_seeds:
                    file_url = urljoin(web_seed, file_info['path'])
                    file_path = os.path.join(download_dir, file_info['path'])
                    
                    # Ensure directory exists
                    os.makedirs(os.path.dirname(file_path), exist_ok=True)
                    
                    task = self._download_file_http(session, file_url, file_path, download_id)
                    tasks.append(task)
                    break  # Try first web seed for now
            
            # Download all files concurrently
            completed_tasks = 0
            for task in asyncio.as_completed(tasks):
                try:
                    await task
                    completed_tasks += 1
                    
                    if self.progress_callback:
                        progress = (completed_tasks / len(tasks)) * 100
                        self.progress_callback({
                            'download_id': download_id,
                            'progress': progress,
                            'completed_files': completed_tasks,
                            'total_files': len(tasks)
                        })
                        
                except Exception as e:
                    logger.error(f"Failed to download file: {str(e)}")
        
        return download_dir
    
    async def _download_file_http(self, session: aiohttp.ClientSession, url: str, 
                                file_path: str, download_id: str):
        """
        Download a single file via HTTP.
        
        Args:
            session: aiohttp session
            url (str): URL to download from
            file_path (str): Local path to save file
            download_id (str): Download identifier
        """
        try:
            async with session.get(url) as response:
                if response.status == 200:
                    with open(file_path, 'wb') as f:
                        async for chunk in response.content.iter_chunked(8192):
                            f.write(chunk)
                    logger.info(f"Downloaded: {os.path.basename(file_path)}")
                else:
                    raise Exception(f"HTTP {response.status}: {url}")
                    
        except Exception as e:
            logger.error(f"Failed to download {url}: {str(e)}")
            raise
    
    def download_magnet_link(self, magnet_link: str, download_id: str) -> str:
        """
        Download from magnet link using libtorrent.
        
        Args:
            magnet_link (str): Magnet URI
            download_id (str): Unique identifier
            
        Returns:
            str: Path to downloaded content
        """
        if not LIBTORRENT_AVAILABLE:
            raise Exception("LibTorrent is not available. Magnet links require LibTorrent support.")
        
        try:
            download_dir = os.path.join(self.download_path, download_id)
            os.makedirs(download_dir, exist_ok=True)
            
            params = {
                'save_path': download_dir,
                'storage_mode': lt.storage_mode_t.storage_mode_sparse,
                'url': magnet_link,
                'paused': False,
                'auto_managed': True
            }
            
            handle = self.lt_session.add_torrent(params)
            
            # Wait for metadata
            logger.info("Waiting for metadata...")
            while not handle.has_metadata():
                time.sleep(1)
            
            logger.info("Metadata received, starting download...")
            
            # Monitor progress
            while not handle.is_seed():
                status = handle.status()
                
                if self.progress_callback:
                    progress_data = {
                        'download_id': download_id,
                        'progress': status.progress * 100,
                        'download_rate': status.download_rate,
                        'upload_rate': status.upload_rate,
                        'num_peers': status.num_peers,
                        'num_seeds': status.num_seeds,
                        'state': str(status.state)
                    }
                    self.progress_callback(progress_data)
                
                time.sleep(1)
            
            logger.info("Download completed successfully")
            return download_dir
            
        except Exception as e:
            logger.error(f"Magnet download failed: {str(e)}")
            raise
    
    def _extract_web_seeds(self, torrent_info: dict) -> List[str]:
        """
        Extract web seed URLs from torrent info.
        
        Args:
            torrent_info (dict): Parsed torrent data
            
        Returns:
            List[str]: List of web seed URLs
        """
        web_seeds = []
        
        # Check for url-list (BEP-19)
        if 'url-list' in torrent_info:
            web_seeds.extend(torrent_info['url-list'])
        
        # Check for httpseeds (BEP-17)
        if 'httpseeds' in torrent_info:
            web_seeds.extend(torrent_info['httpseeds'])
        
        return web_seeds
    
    def _calculate_eta(self, status) -> int:
        """
        Calculate estimated time of arrival.
        
        Args:
            status: LibTorrent status object
            
        Returns:
            int: ETA in seconds
        """
        if status.download_rate <= 0:
            return -1
        
        remaining = status.total_wanted - status.total_done
        return int(remaining / status.download_rate)
    
    def get_download_progress(self, download_id: str) -> Optional[Dict]:
        """
        Get current progress for a download.
        
        Args:
            download_id (str): Download identifier
            
        Returns:
            Optional[Dict]: Progress information or None if not found
        """
        if download_id in self.active_downloads:
            handle = self.active_downloads[download_id]['handle']
            status = handle.status()
            
            return {
                'progress': status.progress * 100,
                'download_rate': status.download_rate,
                'upload_rate': status.upload_rate,
                'num_peers': status.num_peers,
                'num_seeds': status.num_seeds,
                'state': str(status.state),
                'downloaded': status.total_done,
                'total_size': self.active_downloads[download_id]['total_size'],
                'eta': self._calculate_eta(status)
            }
        
        return None
    
    def cancel_download(self, download_id: str):
        """
        Cancel an active download.
        
        Args:
            download_id (str): Download to cancel
        """
        if download_id in self.active_downloads:
            handle = self.active_downloads[download_id]['handle']
            self.lt_session.remove_torrent(handle)
            del self.active_downloads[download_id]
            logger.info(f"Cancelled download: {download_id}")
    
    def cleanup(self):
        """Clean up resources."""
        for download_id in list(self.active_downloads.keys()):
            self.cancel_download(download_id)
        
        if self.session:
            self.session.close()


# Alternative HTTP-only downloader for cases where libtorrent isn't available
class HTTPDownloader:
    """
    Fallback HTTP-only downloader.
    """
    
    def __init__(self, download_path: str = "./downloads", max_workers: int = 10):
        self.download_path = download_path
        self.max_workers = max_workers
        os.makedirs(self.download_path, exist_ok=True)
    
    def download_from_urls(self, file_urls: Dict[str, str], download_id: str) -> str:
        """
        Download files from direct HTTP URLs.
        
        Args:
            file_urls (Dict[str, str]): Mapping of file paths to URLs
            download_id (str): Download identifier
            
        Returns:
            str: Download directory path
        """
        download_dir = os.path.join(self.download_path, download_id)
        os.makedirs(download_dir, exist_ok=True)
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {}
            
            for file_path, url in file_urls.items():
                local_path = os.path.join(download_dir, file_path)
                os.makedirs(os.path.dirname(local_path), exist_ok=True)
                
                future = executor.submit(self._download_single_file, url, local_path)
                futures[future] = file_path
            
            for future in as_completed(futures):
                file_path = futures[future]
                try:
                    future.result()
                    logger.info(f"Downloaded: {file_path}")
                except Exception as e:
                    logger.error(f"Failed to download {file_path}: {str(e)}")
        
        return download_dir
    
    def _download_single_file(self, url: str, local_path: str):
        """Download a single file."""
        response = requests.get(url, stream=True, timeout=30)
        response.raise_for_status()
        
        with open(local_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)


if __name__ == "__main__":
    # Test the downloader
    downloader = TorrentDownloader()
    
    def progress_callback(data):
        print(f"Progress: {data.get('progress', 0):.1f}% - "
              f"Rate: {data.get('download_rate', 0) / 1024:.1f} KB/s")
    
    downloader.set_progress_callback(progress_callback)
    print("TorrentDownloader initialized and ready for use!")