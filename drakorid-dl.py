#!/usr/bin/env python3
"""
DrakorID Downloader CLI - Lightweight downloader for drakorid.co
Usage: python drakorid-dl.py --cookie "session..." --url "https://drakorid.co/nonton/..." --episodes 16
"""

import argparse
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# ANSI colors for terminal output
class Colors:
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BLUE = '\033[94m'
    RESET = '\033[0m'
    BOLD = '\033[1m'

def log_info(msg):
    print(f"{Colors.BLUE}[INFO]{Colors.RESET} {msg}")

def log_success(msg):
    print(f"{Colors.GREEN}[SUCCESS]{Colors.RESET} {msg}")

def log_warning(msg):
    print(f"{Colors.YELLOW}[WARNING]{Colors.RESET} {msg}")

def log_error(msg):
    print(f"{Colors.RED}[ERROR]{Colors.RESET} {msg}")

def extract_slug(url: str) -> str:
    """Extract drama slug from URL."""
    match = re.search(r'drakorid\.co/nonton/([^/]+)', url)
    if match:
        return match.group(1)
    match = re.search(r'^[a-z0-9\-]+$', url)
    if match:
        return url
    log_error(f"Could not extract slug from: {url}")
    sys.exit(1)

def get_download_page_url(slug: str, episode: int) -> str:
    """Generate download page URL for specific episode."""
    return f"https://drakorid.co/download-fast/{slug}/{episode}"

def parse_cookies(cookie_str: str) -> str:
    """Parse cookie from JSON or raw format."""
    import json
    
    # Try parsing as JSON first
    try:
        data = json.loads(cookie_str)
        if 'cookies' in data:
            # Format from browser extension
            parts = []
            for c in data['cookies']:
                parts.append(f"{c['name']}={c['value']}")
            return '; '.join(parts)
    except:
        pass
    
    # Return as-is if already raw cookie string
    return cookie_str

def get_video_url(cookie: str, slug: str, episode: int, quality: str = "720p") -> str:
    """Scrape download page to get actual video URL."""
    import urllib.request
    import urllib.error
    
    url = get_download_page_url(slug, episode)
    
    # Build request with cookie
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    req.add_header('Cookie', cookie)
    
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            html = response.read().decode('utf-8')
    except Exception as e:
        log_error(f"Failed to fetch download page: {e}")
        return None
    
    # Find download links based on quality
    quality_map = {
        "360p": ('360p', 'Download 360p'),
        "480p": ('480p', 'Download 480p'),
        "720p": ('files', 'Download 720p'),
    }
    
    quality_key, quality_label = quality_map.get(quality, ('files', 'Download 720p'))
    
    # Pattern to find download links
    # Example: href="https://s3-bogor.b-cdn.net/...files/...?token=..."
    pattern = rf'href="(https://[^\"]+{quality_key}[^\"]*)"[^>]*>{quality_label}'
    match = re.search(pattern, html)
    
    if not match:
        # Try alternative pattern - just find any download link for quality
        pattern2 = rf'href="(https://[^\"]+\.mp4\?token=[^\"]+)"[^>]*>[^<]*{quality}'
        match = re.search(pattern2, html)
    
    if match:
        video_url = match.group(1)
        log_info(f"Found {quality} URL for episode {episode}")
        return video_url
    
    # Fallback: try to find any mp4 URL
    pattern3 = r'href="(https://[^\"]+\.mp4\?token=[^\"]+)"'
    matches = re.findall(pattern3, html)
    if matches:
        # Return first match (usually 360p)
        log_warning(f"Could not find {quality}, using first available")
        return matches[0]
    
    log_error(f"No download link found for episode {episode}")
    return None

def download_episode(cookie: str, slug: str, episode: int, output_dir: Path, quality: str = "720p") -> bool:
    """Download single episode."""
    filename = f"{slug}-ep-{episode:02d}.mp4"
    filepath = output_dir / filename
    
    # Skip if already exists
    if filepath.exists() and filepath.stat().st_size > 1000:
        log_warning(f"Episode {episode} already exists, skipping...")
        return True
    
    log_info(f"Downloading episode {episode} ({quality})...")
    
    # Get video URL first
    video_url = get_video_url(cookie, slug, episode, quality)
    if not video_url:
        return False
    
    # Build curl command
    cmd = [
        "curl", "-L", "-s",
        "-b", cookie,
        "-o", str(filepath),
        "-w", "%{http_code}",
        video_url
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        
        http_code = result.stdout.strip() if result.stdout else ""
        
        # Check if download was successful
        if http_code == "200" and filepath.exists():
            file_size = filepath.stat().st_size
            if file_size > 10000:  # At least 10KB
                file_size_mb = file_size / (1024 * 1024)
                log_success(f"Episode {episode} downloaded ({file_size_mb:.1f} MB)")
                return True
            else:
                log_error(f"Downloaded file too small: {file_size} bytes")
        else:
            log_error(f"Failed to download episode {episode} (HTTP: {http_code})")
        
        # Clean up failed file
        if filepath.exists():
            filepath.unlink()
        return False
            
    except subprocess.TimeoutExpired:
        log_error(f"Timeout downloading episode {episode}")
        if filepath.exists():
            filepath.unlink()
        return False
    except Exception as e:
        log_error(f"Error downloading episode {episode}: {e}")
        if filepath.exists():
            filepath.unlink()
        return False

def main():
    parser = argparse.ArgumentParser(
        description="DrakorID Downloader - Download drama episodes from drakorid.co",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Using cookie (recommended)
  python drakorid-dl.py --cookie "PHPSESSID=abc123..." --url "https://drakorid.co/nonton/the-scarecrow-2026" --episodes 16

  # Using cookie JSON from browser
  python drakorid-dl.py --cookie '{"cookies":[{"name":"PHPSESSID","value":"..."}]}' --url "..." --episodes 16

  # Using slug directly
  python drakorid-dl.py --cookie "..." --slug the-scarecrow-2026 --episodes 16

  # Download 720p (default)
  python drakorid-dl.py --cookie "..." --url "..." --episodes 16 --quality 720p
        """
    )
    
    # Auth options
    auth_group = parser.add_mutually_exclusive_group(required=True)
    auth_group.add_argument("--cookie", type=str, help="Session cookie (raw string or JSON from browser)")
    
    # URL/Slug options
    url_group = parser.add_mutually_exclusive_group(required=True)
    url_group.add_argument("--url", type=str, help="Full drama URL (e.g., https://drakorid.co/nonton/the-scarecrow-2026)")
    url_group.add_argument("--slug", type=str, help="Drama slug (e.g., the-scarecrow-2026)")
    
    parser.add_argument("--episodes", "-e", type=int, required=True, help="Maximum episode number")
    parser.add_argument("--output", "-o", type=str, default="./downloads", help="Output directory (default: ./downloads)")
    parser.add_argument("--quality", "-q", type=str, default="720p", choices=["360p", "480p", "720p"], help="Video quality (default: 720p)")
    parser.add_argument("--start", "-s", type=int, default=1, help="Start from episode N (default: 1)")
    parser.add_argument("--continue-on-error", "-c", action="store_true", help="Continue downloading even if an episode fails")
    
    args = parser.parse_args()
    
    # Extract slug from URL if provided
    slug = args.slug
    if args.url:
        slug = extract_slug(args.url)
    
    # Parse cookie (handle JSON format)
    cookie = parse_cookies(args.cookie)
    
    # Setup output directory
    output_dir = Path(args.output) / slug
    output_dir.mkdir(parents=True, exist_ok=True)
    
    log_info(f"Starting download for: {slug}")
    log_info(f"Output directory: {output_dir}")
    log_info(f"Episodes: {args.start} to {args.episodes}")
    log_info(f"Quality: {args.quality}")
    print()
    
    # Download each episode
    success_count = 0
    fail_count = 0
    
    for ep in range(args.start, args.episodes + 1):
        if download_episode(cookie, slug, ep, output_dir, args.quality):
            success_count += 1
        else:
            fail_count += 1
            if not args.continue_on_error:
                log_error("Stopping due to download failure. Use --continue-on-error to continue.")
                break
    
    print()
    log_info(f"Download complete: {success_count} successful, {fail_count} failed")
    log_info(f"Files saved to: {output_dir}")

if __name__ == "__main__":
    main()