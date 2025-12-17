try:
    import bencode3
except ImportError:
    # Fallback if bencode3 is not available
    import bencodepy as bencode3
import hashlib
import urllib.parse
from typing import Dict, List, Optional, Union


class TorrentParser:
    """
    A class to parse torrent files and extract metadata.
    """
    
    def __init__(self, torrent_file_path: str):
        """
        Initialize the parser with a torrent file path.
        
        Args:
            torrent_file_path (str): Path to the .torrent file
        """
        self.torrent_file_path = torrent_file_path
        self.torrent_data = None
        self.info_hash = None
        self.parsed_data = {}
        
    def parse(self) -> Dict:
        """
        Parse the torrent file and extract all metadata.
        
        Returns:
            Dict: Parsed torrent metadata
        """
        try:
            with open(self.torrent_file_path, 'rb') as f:
                self.torrent_data = bencode3.bdecode(f.read())
                
            self._extract_basic_info()
            self._extract_file_info()
            self._extract_tracker_info()
            self._calculate_info_hash()
            
            return self.parsed_data
            
        except Exception as e:
            raise Exception(f"Error parsing torrent file: {str(e)}")
    
    def _extract_basic_info(self):
        """Extract basic torrent information."""
        info = self.torrent_data.get('info', {})
        
        self.parsed_data.update({
            'name': info.get('name', '').decode('utf-8') if isinstance(info.get('name'), bytes) else info.get('name', ''),
            'piece_length': info.get('piece length', 0),
            'pieces': info.get('pieces', b''),
            'private': info.get('private', 0),
            'comment': self.torrent_data.get('comment', '').decode('utf-8') if isinstance(self.torrent_data.get('comment'), bytes) else self.torrent_data.get('comment', ''),
            'created_by': self.torrent_data.get('created by', '').decode('utf-8') if isinstance(self.torrent_data.get('created by'), bytes) else self.torrent_data.get('created by', ''),
            'creation_date': self.torrent_data.get('creation date', 0)
        })
    
    def _extract_file_info(self):
        """Extract file information from the torrent."""
        info = self.torrent_data.get('info', {})
        files = []
        total_size = 0
        
        if 'files' in info:
            # Multi-file torrent
            for file_info in info['files']:
                file_path = '/'.join([
                    part.decode('utf-8') if isinstance(part, bytes) else str(part) 
                    for part in file_info['path']
                ])
                file_size = file_info['length']
                
                files.append({
                    'path': file_path,
                    'size': file_size
                })
                total_size += file_size
        else:
            # Single file torrent
            file_name = info.get('name', '').decode('utf-8') if isinstance(info.get('name'), bytes) else info.get('name', '')
            file_size = info.get('length', 0)
            
            files.append({
                'path': file_name,
                'size': file_size
            })
            total_size = file_size
        
        self.parsed_data.update({
            'files': files,
            'total_size': total_size,
            'is_multi_file': 'files' in info
        })
    
    def _extract_tracker_info(self):
        """Extract tracker information."""
        trackers = []
        
        # Primary announce URL
        if 'announce' in self.torrent_data:
            announce = self.torrent_data['announce']
            if isinstance(announce, bytes):
                announce = announce.decode('utf-8')
            trackers.append(announce)
        
        # Additional announce URLs
        if 'announce-list' in self.torrent_data:
            for announce_tier in self.torrent_data['announce-list']:
                for announce in announce_tier:
                    if isinstance(announce, bytes):
                        announce = announce.decode('utf-8')
                    if announce not in trackers:
                        trackers.append(announce)
        
        self.parsed_data['trackers'] = trackers
    
    def _calculate_info_hash(self):
        """Calculate the info hash of the torrent."""
        info = self.torrent_data.get('info', {})
        info_encoded = bencode3.bencode(info)
        self.info_hash = hashlib.sha1(info_encoded).hexdigest()
        self.parsed_data['info_hash'] = self.info_hash
    
    def get_magnet_link(self) -> str:
        """
        Generate a magnet link from the torrent data.
        
        Returns:
            str: Magnet link
        """
        if not self.info_hash:
            self._calculate_info_hash()
        
        magnet_params = {
            'xt': f'urn:btih:{self.info_hash}',
            'dn': urllib.parse.quote(self.parsed_data.get('name', ''))
        }
        
        # Add trackers
        for tracker in self.parsed_data.get('trackers', []):
            magnet_params['tr'] = tracker
        
        magnet_link = 'magnet:?' + '&'.join([f'{k}={v}' for k, v in magnet_params.items()])
        return magnet_link
    
    def get_file_list(self) -> List[Dict]:
        """
        Get a formatted list of files in the torrent.
        
        Returns:
            List[Dict]: List of file information
        """
        return self.parsed_data.get('files', [])
    
    def get_total_size_formatted(self) -> str:
        """
        Get the total size in a human-readable format.
        
        Returns:
            str: Formatted size
        """
        size = self.parsed_data.get('total_size', 0)
        
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return f"{size:.2f} {unit}"
            size /= 1024.0
        return f"{size:.2f} PB"


# Example usage and testing functions
def validate_torrent_file(file_path: str) -> bool:
    """
    Validate if a file is a valid torrent file.
    
    Args:
        file_path (str): Path to the file to validate
        
    Returns:
        bool: True if valid torrent file, False otherwise
    """
    try:
        with open(file_path, 'rb') as f:
            data = bencode3.bdecode(f.read())
            # Check for required fields
            return 'info' in data and 'announce' in data
    except Exception:
        return False


if __name__ == "__main__":
    # Test the parser
    import sys
    
    if len(sys.argv) > 1:
        torrent_file = sys.argv[1]
        if validate_torrent_file(torrent_file):
            parser = TorrentParser(torrent_file)
            data = parser.parse()
            
            print(f"Torrent Name: {data['name']}")
            print(f"Total Size: {parser.get_total_size_formatted()}")
            print(f"Number of Files: {len(data['files'])}")
            print(f"Info Hash: {data['info_hash']}")
            print(f"Magnet Link: {parser.get_magnet_link()}")
        else:
            print("Invalid torrent file!")
    else:
        print("Usage: python torrent_parser.py <torrent_file>")