#!/usr/bin/env python3
"""
DrakorID CLI - Download manager for drakorid.co
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

# Try to import rich for better UI
try:
    from rich.console import Console
    from rich.table import Table
    from rich.prompt import Prompt, Confirm
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, DownloadColumn, TransferSpeedColumn
    from rich import print as rprint
    from rich.panel import Panel
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False
    print("Installing rich for better UI...")
    subprocess.run([sys.executable, "-m", "pip", "install", "rich", "-q"])
    from rich.console import Console
    from rich.table import Table
    from rich.prompt import Prompt, Confirm
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, DownloadColumn, TransferSpeedColumn
    from rich import print as rprint
    from rich.panel import Panel

console = Console()

# Config file
CONFIG_DIR = Path.home() / ".drakorid"
CONFIG_FILE = CONFIG_DIR / "config.json"
COOKIE_FILE = Path(__file__).parent / "cookie.json"

class Colors:
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    RESET = '\033[0m'
    BOLD = '\033[1m'

def log_info(msg):
    console.print(f"[blue][INFO][/blue] {msg}")

def log_success(msg):
    console.print(f"[green][SUCCESS][/green] {msg}")

def log_warning(msg):
    console.print(f"[yellow][WARNING][/yellow] {msg}")

def log_error(msg):
    console.print(f"[red][ERROR][/red] {msg}")

def load_config() -> dict:
    """Load config from JSON file."""
    config = {
        "cookie": "",
        "default_quality": "720p",
        "default_output": "./downloads"
    }
    
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, 'r') as f:
            config.update(json.load(f))
    
    # Load cookie from cookie.json if exists (priority over config)
    if COOKIE_FILE.exists():
        with open(COOKIE_FILE, 'r') as f:
            cookie_data = json.load(f)
        config["cookie"] = json.dumps(cookie_data)
    
    return config

def save_config(config: dict):
    """Save config to JSON file."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)

def parse_cookies(cookie_str: str) -> str:
    """Parse cookie from JSON or raw format."""
    try:
        data = json.loads(cookie_str)
        if 'cookies' in data:
            parts = []
            for c in data['cookies']:
                parts.append(f"{c['name']}={c['value']}")
            return '; '.join(parts)
    except:
        pass
    return cookie_str

def extract_slug(url: str) -> str:
    """Extract drama slug from URL."""
    match = re.search(r'drakorid\.co/nonton/([^/]+)', url)
    if match:
        return match.group(1)
    match = re.search(r'^[a-z0-9\-]+$', url)
    if match:
        return url
    return None

def get_video_url(cookie: str, slug: str, episode: int, quality: str = "720p") -> str:
    """Scrape download page to get actual video URL."""
    import urllib.request
    
    url = f"https://drakorid.co/download-fast/{slug}/{episode}"
    
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
    req.add_header('Cookie', cookie)
    
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            html = response.read().decode('utf-8')
    except Exception as e:
        log_error(f"Failed to fetch: {e}")
        return None
    
    quality_map = {
        "360p": ('360p', 'Download 360p'),
        "480p": ('480p', 'Download 480p'),
        "720p": ('files', 'Download 720p'),
    }
    
    quality_key, quality_label = quality_map.get(quality, ('files', 'Download 720p'))
    pattern = rf'href="(https://[^\"]+{quality_key}[^\"]*)"[^>]*>{quality_label}'
    match = re.search(pattern, html)
    
    if match:
        return match.group(1)
    
    # Fallback
    pattern3 = r'href="(https://[^\"]+\.mp4\?token=[^\"]+)"'
    matches = re.findall(pattern3, html)
    if matches:
        return matches[0]
    
    return None

def get_episode_count(cookie: str, slug: str) -> int:
    """Detect total episodes from drama page."""
    import urllib.request
    
    url = f"https://drakorid.co/nonton/{slug}"
    
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
    req.add_header('Cookie', cookie)
    
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            html = response.read().decode('utf-8')
    except Exception as e:
        log_error(f"Failed to fetch drama page: {e}")
        return None
    
    # Look for episode count in various patterns
    patterns = [
        r'Episode\s*/\s*Episodes?:\s*(\d+)',
        r'Total\s*Episodes?:\s*(\d+)',
        r'(\d+)\s*Episodes?',
        r'episode\s*(\d+)',
        r'Eps\s*(\d+)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            return int(match.group(1))
    
    # Alternative: count download links
    download_pattern = r'download-fast/[^/]+/(\d+)'
    episodes = re.findall(download_pattern, html)
    if episodes:
        return max(int(ep) for ep in episodes)
    
    return None

def search_drama(cookie: str, query: str) -> list:
    """Search for drama by title.
    
    Note: DrakorID uses JavaScript for search, so results may be limited.
    If search fails, user can open browser to search manually.
    """
    import urllib.request
    from urllib.parse import quote
    
    url = f"https://drakorid.co/cari.html?search={quote(query)}"
    
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
    if cookie:
        req.add_header('Cookie', cookie)
    
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            html = response.read().decode('utf-8')
    except Exception as e:
        log_warning(f"Search failed: {e}")
        return []
    
    results = []
    
    # Try various patterns
    patterns = [
        r'<a[^>]+href=["\']?(/nonton/[^"\'>\s]+)["\']?[^>]*>([^<]+)</a>',
        r'href=["\'](/nonton/[^"\']+)["\'][^>]*>\s*([^<]+)',
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, html, re.IGNORECASE)
        for slug, title in matches:
            title = re.sub(r'<[^>]+>', '', title).strip()
            if title and len(title) > 2:
                slug = slug.strip('/')
                results.append({
                    'title': title,
                    'url': f'https://drakorid.co/nonton/{slug}'
                })
    
    # Also check for known dramas that might match
    # Fallback: just use the slug pattern found
    slug_pattern = r'/nonton/([a-z0-9\-]+)/?'
    slugs = re.findall(slug_pattern, html)
    
    # Remove duplicates
    seen = {}
    unique_results = []
    for r in results:
        if r['url'] not in seen:
            seen[r['url']] = True
            unique_results.append(r)
    
    return unique_results[:10]

def download_episode(cookie: str, slug: str, episode: int, output_dir: Path, quality: str = "720p", show_progress: bool = True) -> bool:
    """Download single episode with progress bar."""
    import urllib.request
    
    filename = f"{slug}-ep-{episode:02d}.mp4"
    filepath = output_dir / filename
    
    if filepath.exists() and filepath.stat().st_size > 10000:
        log_warning(f"Episode {episode} already exists, skipping...")
        return True
    
    log_info(f"Downloading episode {episode} ({quality})...")
    
    video_url = get_video_url(cookie, slug, episode, quality)
    if not video_url:
        return False
    
    try:
        # Create request with cookie
        req = urllib.request.Request(video_url)
        req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
        req.add_header('Cookie', cookie)
        
        # Get content length first
        with urllib.request.urlopen(req, timeout=30) as response:
            total_size = int(response.headers.get('Content-Length', 0))
            if total_size == 0:
                total_size = -1  # Unknown size
            
            # For known sizes, show progress bar
            if show_progress and total_size > 0:
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(bar_width=40),
                    TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                    TextColumn("{task.completed}/{task.total} MB"),
                    console=console
                ) as progress:
                    downloaded = 0
                    task = progress.add_task(
                        f"Episode {episode}", 
                        total=int(total_size / (1024 * 1024))  # MB
                    )
                    
                    # Download with chunked reading
                    with open(filepath, 'wb') as f:
                        while True:
                            chunk = response.read(1024 * 1024)  # 1MB chunks
                            if not chunk:
                                break
                            f.write(chunk)
                            downloaded += len(chunk)
                            progress.update(task, completed=int(downloaded / (1024 * 1024)))
            else:
                # Simple download without progress
                with open(filepath, 'wb') as f:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
        
        # Verify download
        if filepath.exists():
            file_size = filepath.stat().st_size
            if file_size > 10000:
                file_size_mb = file_size / (1024 * 1024)
                log_success(f"Episode {episode} downloaded ({file_size_mb:.1f} MB)")
                return True
        
        if filepath.exists():
            filepath.unlink()
        return False
        
    except Exception as e:
        log_error(f"Error: {e}")
        if filepath.exists():
            filepath.unlink()
        return False

def show_banner():
    """Show ASCII art banner."""
    banner = """
[bold cyan]
╔═══════════════════════════════════════════╗
║     🦅 DrakorID Downloader CLI 🦅          ║
║     Download Drama Korea with Ease         ║
╚═══════════════════════════════════════════╝
[/bold cyan]"""
    console.print(banner)

def show_menu():
    """Show main menu."""
    table = Table(title="[bold]Main Menu[/bold]", show_header=False, box=None)
    table.add_column("No.", style="cyan", width=4)
    table.add_column("Menu", style="white")
    
    table.add_row("1", "📥 Download Drama")
    table.add_row("2", "🍪 Update Cookie")
    table.add_row("3", "📚 Generate Library (HTML)")
    table.add_row("4", "⚙️  Settings")
    table.add_row("5", "📁 Open Downloads Folder")
    table.add_row("6", "❌ Exit")
    
    console.print(table)

def menu_download(config: dict):
    """Download drama menu."""
    console.print("\n[bold cyan]📥 Download Drama[/bold cyan]")
    console.print("-" * 40)
    
    # Check cookie
    if not config.get("cookie"):
        log_error("Cookie not set! Please update cookie first (Menu 2)")
        return
    
    cookie = parse_cookies(config["cookie"])
    
    # Get URL directly
    url = Prompt.ask("[bold]Enter drama URL[/bold]", default="https://drakorid.co/nonton/")
    
    if not url or "drakorid.co" not in url:
        log_error("Invalid URL!")
        return
    
    
    slug = extract_slug(url)
    if not slug:
        log_error("Could not extract drama slug from URL!")
        return
    
    console.print(f"\n[green]Drama slug:[/green] {slug}")
    
    # Auto detect episodes
    console.print("\n[yellow]Detecting total episodes...[/yellow]")
    total_eps = get_episode_count(cookie, slug)
    
    if total_eps:
        console.print(f"[green]Found {total_eps} episodes![/green]")
        use_auto = Confirm.ask(f"Use auto-detected ({total_eps} episodes)?", default=True)
        if use_auto:
            max_eps = total_eps
        else:
            max_eps = Prompt.ask("Enter max episode number", default="16")
            max_eps = int(max_eps) if max_eps.isdigit() else 16
    else:
        log_warning("Could not auto-detect episodes")
        max_eps = Prompt.ask("Enter max episode number", default="16")
        max_eps = int(max_eps) if max_eps.isdigit() else 16
    
    # Episode selection
    console.print("\n[bold]Download Options:[/bold]")
    console.print("1. Download All Episodes")
    console.print("2. Download Single Episode")
    console.print("3. Download Range (e.g., 1-10)")
    
    choice = Prompt.ask("Select option", choices=["1", "2", "3"], default="1")
    
    if choice == "1":
        start_ep = 1
        end_ep = max_eps
    elif choice == "2":
        start_ep = Prompt.ask("Episode number", default="1")
        start_ep = int(start_ep) if start_ep.isdigit() else 1
        end_ep = start_ep
    else:
        range_str = Prompt.ask("Episode range (e.g., 1-10)", default="1-10")
        try:
            start_ep, end_ep = map(int, range_str.split("-"))
        except:
            start_ep, end_ep = 1, max_eps
    
    # Quality selection
    quality = Prompt.ask(
        "Select quality",
        choices=["360p", "480p", "720p"],
        default=config.get("default_quality", "720p")
    )
    
    # Output directory
    output_dir = Path(config.get("default_output", "./downloads")) / slug
    output_dir.mkdir(parents=True, exist_ok=True)
    
    console.print(f"\n[bold]Summary:[/bold]")
    console.print(f"  Drama: {slug}")
    console.print(f"  Episodes: {start_ep} - {end_ep}")
    console.print(f"  Quality: {quality}")
    console.print(f"  Output: {output_dir}")
    
    if not Confirm.ask("\n[bold]Start download?[/bold]", default=True):
        return
    
    console.print("\n[bold cyan]📥 Starting Download...[/bold cyan]\n")
    
    success = 0
    failed = 0
    
    for ep in range(start_ep, end_ep + 1):
        if download_episode(cookie, slug, ep, output_dir, quality):
            success += 1
        else:
            failed += 1
            if not Confirm.ask(f"Episode {ep} failed. Continue?", default=True):
                break
    
    console.print(f"\n[bold]Download Complete![/bold]")
    console.print(f"  [green]Success: {success}[/green]")
    console.print(f"  [red]Failed: {failed}[/red]")
    console.print(f"  Files: {output_dir}")

def menu_update_cookie(config: dict):
    """Update cookie menu."""
    console.print("\n[bold cyan]🍪 Update Cookie[/bold cyan]")
    console.print("-" * 40)
    
    console.print("[yellow]Instructions:[/yellow]")
    console.print("1. Login to drakorid.co in your browser")
    console.print("2. Export cookies (PHPSESSID, login, jwtlogin)")
    console.print(f"3. Edit file: [green]{COOKIE_FILE}[/green]")
    console.print()
    
    # Show current cookie status
    if COOKIE_FILE.exists():
        with open(COOKIE_FILE, 'r') as f:
            data = json.load(f)
        console.print("[green]✓ cookie.json found[/green]")
        console.print(f"  Cookies: {len(data.get('cookies', []))}")
        for c in data.get('cookies', []):
            console.print(f"  - {c['name']}: {c['value'][:30]}...")
    else:
        console.print("[red]✗ cookie.json not found[/red]")
    
    console.print(f"\n[bold]File location:[/bold] {COOKIE_FILE}")
    console.print("\n[dim]Edit cookie.json directly via nano/vim:[/dim]")
    console.print(f"  [cyan]nano {COOKIE_FILE}[/cyan]")
    
    # Option to reload
    if Confirm.ask("\n[bold]Reload cookie from file?[/bold]", default=True):
        if COOKIE_FILE.exists():
            with open(COOKIE_FILE, 'r') as f:
                cookie_data = json.load(f)
            config["cookie"] = json.dumps(cookie_data)
            save_config(config)
            log_success("Cookie reloaded from cookie.json!")
        else:
            log_error(f"File not found: {COOKIE_FILE}")

def generate_library_html(output_dir: Path):
    """Generate HTML library from downloaded dramas."""
    import time
    
    # Read templates
    template_dir = Path(__file__).parent / "templates"
    index_template = (template_dir / "index.html").read_text()
    player_template = (template_dir / "player.html").read_text()
    
    dramas = []
    total_episodes = 0
    
    # Scan directories in output folder
    if output_dir.exists():
        for drama_dir in output_dir.iterdir():
            if drama_dir.is_dir():
                episodes = list(drama_dir.glob("*.mp4"))
                if episodes:
                    # Sort episodes
                    episodes.sort()
                    dramas.append({
                        'title': drama_dir.name,
                        'slug': drama_dir.name,
                        'episodes': episodes,
                        'count': len(episodes)
                    })
                    total_episodes += len(episodes)
    
    if not dramas:
        # Empty state
        content = '''
        <div class="empty-state">
            <h2>Belum ada drama yang di-download</h2>
            <p>Gunakan CLI untuk mendownload drama kesukaanmu</p>
        </div>
        '''
    else:
        # Generate drama cards
        cards = []
        for drama in dramas:
            cover_emoji = "🎬"
            cards.append(f'''
            <div class="drama-card" onclick="window.location.href='{drama['slug']}/index.html'">
                <div class="drama-cover">{cover_emoji}</div>
                <div class="drama-info">
                    <div class="drama-title">{drama['title']}</div>
                    <div class="drama-meta">
                        <span>📺 {drama['count']} episode</span>
                    </div>
                </div>
            </div>
            ''')
        
        content = f'<div class="dramas-grid">{"".join(cards)}</div>'
    
    # Generate index.html
    index_html = index_template.replace("{{total_dramas}}", str(len(dramas)))
    index_html = index_html.replace("{{total_episodes}}", str(total_episodes))
    index_html = index_html.replace("{{content}}", content)
    index_html = index_html.replace("{{date}}", time.strftime("%Y-%m-%d %H:%M"))
    
    # Save index.html to output directory
    output_dir_html = output_dir / "index.html"
    output_dir_html.write_text(index_html)
    
    # Generate per-drama pages
    for drama in dramas:
        drama_dir = output_dir / drama['slug']
        drama_dir.mkdir(exist_ok=True)
        
        # Generate episode links
        episode_links = []
        for ep in drama['episodes']:
            ep_name = ep.stem + ".html"  # Use HTML file
            ep_num = int(ep.stem.split('-ep-')[-1]) if '-ep-' in ep.stem else 1
            episode_links.append(f'''
            <div class="episode-item" onclick="window.location.href='{ep_name}'">
                <a href="{ep_name}">Episode {ep_num}</a>
            </div>
            ''')
        
        # Generate player pages for each episode
        for i, ep in enumerate(drama['episodes'], 1):
            ep_num = int(ep.name.split('-ep-')[-1].replace('.mp4', '')) if '-ep-' in ep.name else i
            
            # Navigation
            prev_url = drama['episodes'][i-2].name if i > 1 else None
            next_url = drama['episodes'][i].name if i < len(drama['episodes']) else None
            
            prev_class = "" if prev_url else "disabled"
            next_class = "" if next_url else "disabled"
            prev_url = prev_url or "#"
            next_url = next_url or "#"
            
            # Generate episode links for sidebar
            ep_links = ""
            for j, ep_file in enumerate(drama['episodes'], 1):
                active = "active" if j == i else ""
                ep_links += f'''
                <div class="episode-item {active}">
                    <a href="{ep_file.name}">Episode {j}</a>
                </div>
                '''
            
            player_html = player_template.replace("{{title}}", drama['title'])
            player_html = player_html.replace("{{current_ep}}", str(ep_num))
            player_html = player_html.replace("{{total_eps}}", str(len(drama['episodes'])))
            player_html = player_html.replace("{{video_url}}", ep.name)
            player_html = player_html.replace("{{prev_url}}", prev_url)
            player_html = player_html.replace("{{next_url}}", next_url)
            player_html = player_html.replace("{{prev_class}}", prev_class)
            player_html = player_html.replace("{{next_class}}", next_class)
            player_html = player_html.replace("{{episode_links}}", ep_links)
            player_html = player_html.replace("{{date}}", time.strftime("%Y-%m-%d %H:%M"))
            
            # Save as .html (replace .mp4 extension)
            html_filename = ep.stem + ".html"
            (drama_dir / html_filename).write_text(player_html)
        
        # Generate drama index
        drama_index = index_template.replace("{{total_dramas}}", "1")
        drama_index = drama_index.replace("{{total_episodes}}", str(drama['count']))
        
        drama_cards = f'''
        <div class="dramas-grid">
            <div class="drama-card">
                <div class="drama-cover">🎬</div>
                <div class="drama-info">
                    <div class="drama-title">{drama['title']}</div>
                    <div class="drama-meta">
                        <span>📺 {drama['count']} episode</span>
                    </div>
                </div>
            </div>
        </div>
        '''
        drama_index = drama_index.replace("{{content}}", drama_cards)
        drama_index = drama_index.replace("{{date}}", time.strftime("%Y-%m-%d %H:%M"))
        
        (drama_dir / "index.html").write_text(drama_index)
    
    return len(dramas)

def menu_generate_library(config: dict):
    """Generate HTML library."""
    output_dir = Path(config.get("default_output", "./downloads"))
    
    console.print("\n[bold cyan]📚 Generate Library[/bold cyan]")
    console.print("-" * 40)
    
    log_info(f"Scanning: {output_dir}")
    
    count = generate_library_html(output_dir)
    
    if count > 0:
        log_success(f"Library generated with {count} dramas!")
        console.print(f"\n[green]Open in browser:[/green] file://{output_dir.absolute()}/index.html")
        
        if Confirm.ask("\n[bold]Open library in browser?[/bold]", default=True):
            import subprocess
            subprocess.run(["xdg-open", str(output_dir / "index.html")] if os.name == "posix" else ["open", str(output_dir / "index.html")])
    else:
        log_warning("No downloaded dramas found!")

def menu_settings(config: dict):
    """Settings menu."""
    while True:
        console.print("\n[bold cyan]⚙️  Settings[/bold cyan]")
        console.print("-" * 40)
        
        table = Table(show_header=False, box=None)
        table.add_column("No.", style="cyan", width=4)
        table.add_column("Setting", style="white")
        table.add_column("Value", style="green")
        
        table.add_row("1", "Default Quality", config.get("default_quality", "720p"))
        table.add_row("2", "Default Output", config.get("default_output", "./downloads"))
        table.add_row("3", "← Back to Main Menu")
        
        console.print(table)
        
        choice = Prompt.ask("Select", choices=["1", "2", "3"], default="3")
        
        if choice == "1":
            quality = Prompt.ask(
                "Select default quality",
                choices=["360p", "480p", "720p"],
                default=config.get("default_quality", "720p")
            )
            config["default_quality"] = quality
            save_config(config)
            log_success("Setting saved!")
        elif choice == "2":
            output = Prompt.ask("Default output folder", default=config.get("default_output", "./downloads"))
            config["default_output"] = output
            save_config(config)
            log_success("Setting saved!")
        elif choice == "3":
            break

def main():
    """Main function."""
    config = load_config()
    
    while True:
        console.clear()
        show_banner()
        console.print()
        
        # Show cookie status
        if config.get("cookie"):
            console.print("[green]✓ Cookie is set[/green]")
        else:
            console.print("[red]✗ Cookie not set[/red]")
        
        console.print()
        show_menu()
        
        choice = Prompt.ask("\n[bold]Select menu[/bold]", choices=["1", "2", "3", "4", "5", "6"], default="1")
        
        if choice == "1":
            menu_download(config)
            Prompt.ask("\n[dim]Press Enter to continue...[/dim]", default="")
        elif choice == "2":
            menu_update_cookie(config)
            Prompt.ask("\n[dim]Press Enter to continue...[/dim]", default="")
        elif choice == "3":
            menu_generate_library(config)
            Prompt.ask("\n[dim]Press Enter to continue...[/dim]", default="")
        elif choice == "4":
            menu_settings(config)
        elif choice == "5":
            output = config.get("default_output", "./downloads")
            console.print(f"[cyan]Opening:[/cyan] {output}")
            subprocess.run(["xdg-open", output] if os.name == "posix" else ["open", output])
        elif choice == "6":
            console.print("[cyan]Goodbye! 👋[/cyan]")
            break

if __name__ == "__main__":
    main()