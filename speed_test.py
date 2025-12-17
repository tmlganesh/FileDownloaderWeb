#!/usr/bin/env python3
"""
Speed test script for TorrentToZip application.
Tests the aggressive download optimizations.
"""

import asyncio
import aiohttp
import time
import os

async def test_download_speed():
    """Test the download speed with our aggressive optimizations."""
    
    # Test URLs (large files for speed testing)
    test_urls = [
        "http://speedtest.ftp.otenet.gr/files/test100k.db",  # 100KB test file
        "http://speedtest.ftp.otenet.gr/files/test1Mb.db",   # 1MB test file
        "http://speedtest.ftp.otenet.gr/files/test10Mb.db",  # 10MB test file (if available)
    ]
    
    # Aggressive connector settings (same as in main.py)
    connector = aiohttp.TCPConnector(
        limit=100,
        limit_per_host=50,
        ttl_dns_cache=300,
        use_dns_cache=True,
        enable_cleanup_closed=False
    )
    
    # Aggressive timeout settings
    timeout = aiohttp.ClientTimeout(
        total=None,
        connect=10,
        sock_read=30
    )
    
    # Aggressive session settings
    async with aiohttp.ClientSession(
        connector=connector,
        timeout=timeout,
        headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1'
        }
    ) as session:
        
        for url in test_urls:
            try:
                print(f"\nTesting download from: {url}")
                start_time = time.time()
                
                async with session.get(url) as response:
                    if response.status == 200:
                        total_size = int(response.headers.get('content-length', 0))
                        downloaded = 0
                        chunk_size = 64 * 1024  # 64KB chunks for maximum speed
                        
                        filename = f"test_download_{int(time.time())}.tmp"
                        
                        with open(filename, 'wb') as f:
                            async for chunk in response.content.iter_chunked(chunk_size):
                                f.write(chunk)
                                downloaded += len(chunk)
                        
                        end_time = time.time()
                        duration = end_time - start_time
                        
                        if duration > 0:
                            speed_bps = downloaded / duration
                            speed_mbps = (speed_bps * 8) / (1024 * 1024)  # Convert to Mbps
                            speed_kbps = speed_bps / 1024  # Convert to KB/s
                            
                            print(f"  File size: {downloaded:,} bytes ({downloaded/1024/1024:.2f} MB)")
                            print(f"  Duration: {duration:.2f} seconds")
                            print(f"  Speed: {speed_kbps:.1f} KB/s ({speed_mbps:.1f} Mbps)")
                            
                            if speed_mbps > 100:
                                print(f"  ✅ Excellent speed! Approaching target performance.")
                            elif speed_mbps > 50:
                                print(f"  ⚡ Good speed, but can be optimized further.")
                            else:
                                print(f"  ⚠️  Speed below target. Check connection and optimization settings.")
                        
                        # Clean up test file
                        try:
                            os.remove(filename)
                        except:
                            pass
                    else:
                        print(f"  ❌ Failed to download: HTTP {response.status}")
                        
            except Exception as e:
                print(f"  ❌ Error testing {url}: {str(e)}")

def show_optimization_info():
    """Display information about the aggressive optimizations."""
    print("🚀 AGGRESSIVE SPEED OPTIMIZATIONS IMPLEMENTED:")
    print("\n📡 HTTP Client Optimizations:")
    print("   • 100 total connections, 50 per host")
    print("   • DNS caching enabled with 5-minute TTL")
    print("   • Connection cleanup disabled for speed")
    print("   • Aggressive timeout settings")
    
    print("\n🔄 Download Techniques:")
    print("   • Multiple parallel connections per file")
    print("   • Range request support for chunked downloading")
    print("   • Connection multiplication (8 simultaneous connections)")
    print("   • Large chunk sizes (512KB) for reduced overhead")
    
    print("\n💾 File I/O Optimizations:")
    print("   • Memory mapping (mmap) for large files")
    print("   • Asynchronous file operations (aiofiles)")
    print("   • Direct memory writes to reduce CPU overhead")
    
    print("\n⚡ Parallel Processing:")
    print("   • Multi-source downloading from different URLs")
    print("   • Concurrent chunk downloading")
    print("   • Threaded file creation and ZIP packaging")
    
    print("\n🎯 Target Performance: 600 Mbps")
    print("   Note: Actual speeds depend on server capabilities and network conditions")

if __name__ == "__main__":
    print("=" * 60)
    print("🏎️  TORRENTTOZIP SPEED TEST")
    print("=" * 60)
    
    show_optimization_info()
    
    print("\n" + "=" * 60)
    print("🧪 RUNNING SPEED TESTS...")
    print("=" * 60)
    
    try:
        asyncio.run(test_download_speed())
    except KeyboardInterrupt:
        print("\n⏹️  Speed test cancelled by user.")
    except Exception as e:
        print(f"\n❌ Speed test failed: {str(e)}")
    
    print("\n" + "=" * 60)
    print("✅ SPEED TEST COMPLETE")
    print("=" * 60)
    print("\n💡 TIP: For maximum speeds:")
    print("   1. Use torrent files with HTTP web seeds")
    print("   2. Ensure servers support range requests")
    print("   3. Test with large files (>100MB) for accurate measurements")
    print("   4. Check that no antivirus is throttling connections")