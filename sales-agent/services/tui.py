"""Terminal User Interface (TUI) for the Windows Sales Agent.
Uses standard ANSI codes for cross-platform colors, layouts, and loaders.
"""
import os
import sys
import time
import re
import threading
import requests
from datetime import datetime
from pathlib import Path
from loguru import logger
import config.settings as settings
from database.repository import get_stats


try:
    import msvcrt
except ImportError:
    msvcrt = None


# ANSI color codes
CLEAR_SCREEN = "\033[H\033[2J"
CURSOR_HOME = "\033[H"
RESET = "\033[0m"
BOLD = "\033[1m"
GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
CYAN = "\033[36m"
WHITE = "\033[37m"
PURPLE = "\033[95m"
MAGENTA = "\033[35m"

# High-intensity colors
BRIGHT_GREEN = "\033[92m"
BRIGHT_YELLOW = "\033[93m"
BRIGHT_RED = "\033[91m"
BRIGHT_BLUE = "\033[94m"
BRIGHT_MAGENTA = "\033[95m"
BRIGHT_CYAN = "\033[96m"
DARK_GRAY = "\033[90m"

DOT_GREEN = f"{BRIGHT_GREEN}●{RESET}"
DOT_RED = f"{BRIGHT_RED}●{RESET}"
DOT_YELLOW = f"{BRIGHT_YELLOW}●{RESET}"
DOT_BLUE = f"{BRIGHT_BLUE}●{RESET}"

# Enable ANSI codes on Windows
if sys.platform == "win32":
    os.system("color")


def strip_ansi(text: str) -> str:
    """Strip ANSI escape sequences from a string to measure display width."""
    ansi_escape = re.compile(r'\x1b\[[0-9;]*[a-zA-Z]')
    return ansi_escape.sub('', text)


def get_display_width(text: str) -> int:
    """Calculate actual printable console display width of a string including emojis."""
    plain = strip_ansi(text)
    width = 0
    for char in plain:
        o = ord(char)
        # Emojis and miscellaneous symbols/pictographs usually occupy 2 console columns
        if (0x1F300 <= o <= 0x1F9FF) or (0x2600 <= o <= 0x27BF) or (0x2300 <= o <= 0x23FF) or (0x2B50 <= o <= 0x2B55):
            width += 2
        elif 0x4E00 <= o <= 0x9FFF: # CJK range
            width += 2
        else:
            width += 1
    return width


def truncate_ansi(s: str, max_w: int) -> str:
    """Truncate string s containing ANSI sequences to max_w display width, keeping ANSI codes."""
    res = []
    w = 0
    i = 0
    n = len(s)
    ansi_regex = re.compile(r'^\x1b\[[0-9;]*[a-zA-Z]')
    
    while i < n:
        # Check if there is an ANSI sequence starting at i
        match = ansi_regex.match(s, i)
        if match:
            seq = match.group(0)
            res.append(seq)
            i += len(seq)
            continue
        
        # Non-ANSI character
        char = s[i]
        o = ord(char)
        char_w = 2 if (0x1F300 <= o <= 0x1F9FF) or (0x2600 <= o <= 0x27BF) or (0x2300 <= o <= 0x23FF) or (0x2B50 <= o <= 0x2B55) or (0x4E00 <= o <= 0x9FFF) else 1
        if w + char_w > max_w:
            res.append(RESET)
            break
        res.append(char)
        w += char_w
        i += 1
    return "".join(res)


def pad_line(left_part: str, right_part: str, total_width: int) -> str:
    """Pad the middle of a line with spaces so total width matches total_width. Truncates left_part if it exceeds width."""
    lw = get_display_width(left_part)
    rw = get_display_width(right_part)
    
    if lw + rw > total_width:
        allowed_lw = total_width - rw
        if allowed_lw > 3:
            left_part = truncate_ansi(left_part, allowed_lw - 3) + "..."
        else:
            left_part = truncate_ansi(left_part, allowed_lw)
        lw = get_display_width(left_part)
        
    spaces_needed = total_width - lw - rw
    if spaces_needed < 0:
        spaces_needed = 0
    return f"{left_part}{' ' * spaces_needed}{right_part}"


def make_top_border(label: str, total_inside_width: int, color: str = CYAN) -> str:
    if not label:
        return f"{color}{BOLD}╭{'─' * total_inside_width}╮{RESET}"
    else:
        prefix = "─ "
        suffix = " "
        lbl_str = f"{prefix}{label}{suffix}"
        lbl_w = get_display_width(lbl_str)
        fill_w = total_inside_width - lbl_w
        if fill_w < 0:
            fill_w = 0
        return f"{color}{BOLD}╭{lbl_str}{'─' * fill_w}╮{RESET}"


def make_middle_divider(label: str, total_inside_width: int, color: str = CYAN) -> str:
    if not label:
        return f"{color}{BOLD}├{'─' * total_inside_width}┤{RESET}"
    else:
        prefix = "─ "
        suffix = " "
        lbl_str = f"{prefix}{label}{suffix}"
        lbl_w = get_display_width(lbl_str)
        fill_w = total_inside_width - lbl_w
        if fill_w < 0:
            fill_w = 0
        return f"{color}{BOLD}├{lbl_str}{'─' * fill_w}┤{RESET}"


def make_bottom_border(total_inside_width: int, color: str = CYAN) -> str:
    return f"{color}{BOLD}╰{'─' * total_inside_width}╯{RESET}"


def make_split_top_border(w1: int, w2: int, color: str = BLUE) -> str:
    return f"{color}{BOLD}╭{'─' * w1}┬{'─' * w2}╮{RESET}"


def make_split_middle_divider(w1: int, w2: int, color: str = BLUE) -> str:
    return f"{color}{BOLD}├{'─' * w1}┼{'─' * w2}┤{RESET}"


def make_split_bottom_border(w1: int, w2: int, color: str = BLUE) -> str:
    return f"{color}{BOLD}╰{'─' * w1}┴{'─' * w2}╯{RESET}"


def make_gradient_bar(ratio: float, width: int = 30) -> str:
    """Create a premium smooth gradient block progress bar."""
    blocks = ['', '▏', '▎', '▍', '▌', '▋', '▊', '▉', '█']
    f = ratio * width
    filled_len = int(f)
    rem = f - filled_len
    rem_char = blocks[int(rem * 8)] if filled_len < width else ""
    
    bar_str = ""
    for j in range(width):
        if j < filled_len:
            pos_ratio = j / width
            if pos_ratio < 0.33:
                color = BRIGHT_MAGENTA
            elif pos_ratio < 0.66:
                color = BRIGHT_CYAN
            else:
                color = BRIGHT_GREEN
            bar_str += f"{color}█{RESET}"
        elif j == filled_len and rem_char:
            pos_ratio = j / width
            if pos_ratio < 0.33:
                color = BRIGHT_MAGENTA
            elif pos_ratio < 0.66:
                color = BRIGHT_CYAN
            else:
                color = BRIGHT_GREEN
            bar_str += f"{color}{rem_char}{RESET}"
        else:
            bar_str += f"{DARK_GRAY}░{RESET}"
    return bar_str


def get_status_tag(status: str) -> str:
    """Return a styled status badge."""
    if status == "ok":
        return f"{BRIGHT_GREEN}[  OK  ]{RESET}"
    elif status == "failed":
        return f"{BRIGHT_RED}[ FAIL ]{RESET}"
    elif status == "warning":
        return f"{BRIGHT_YELLOW}[ WARN ]{RESET}"
    elif status == "paused":
        return f"{BRIGHT_YELLOW}[ PAUS ]{RESET}"
    elif status == "stopped":
        return f"{BRIGHT_RED}[ STOP ]{RESET}"
    elif status == "loading":
        spin_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        s = spin_chars[int(time.time() * 5) % len(spin_chars)]
        return f"{BRIGHT_BLUE}[ {s}WAIT ]{RESET}"
    else:
        return f"{BRIGHT_YELLOW}[ {status[:4]:<4} ]{RESET}"


def format_checkpoint_item(label: str, status: str, prefix: str) -> str:
    """Format single checkpoint line inside connection profile box."""
    badge = get_status_tag(status)
    padding_len = 12 - len(label)
    label_padded = label + " " * padding_len
    # Ensure the prefix + space is exactly 3 columns wide
    prefix_w = get_display_width(prefix)
    spacer = " " * (3 - prefix_w)
    return f"{prefix}{spacer}{label_padded} : {badge}"


def print_header():
    lines = [
        r"//////////////////////////////////////////////////////////////////",
        r"//                                                              //",
        r"//    ____      _     ____  _   _   ___   ____    ___   _  __   //",
        r"//   |  _ \    / \   / ___|| \ | | / _ \ |  _ \  / _ \ | |/ /   //",
        r"//   | |_) |  / _ \ | |  _ |  \| || | | || |_) || | | || ' /    //",
        r"//   |  _ <  / ___ \| |_| || |\  || |_| ||  _ < | |_| || . \    //",
        r"//   |_| \_\/_/   \_\\____||_| \_| \___/ |_| \_\ \___/ |_|\_\   //",
        r"//    _____  __  __     _     ___  _                            //",
        r"//   | ____||  \/  |   / \   |_ _|| |                           //",
        r"//   |  _|  | |\/| |  / _ \   | | | |                           //",
        r"//   | |___ | |  | | / ___ \  | | | |___                        //",
        r"//   |_____||_|  |_|/_/   \_\|___||_____|                       //",
        r"//    ____   _____  ____ __     __ ___  ____  _____             //",
        r"//   / ___| | ____||  _ \\ \   / /|_ _|/ ___|| ____|            //",
        r"//   \___ \ |  _|  | |_) |\ \ / /  | || |    |  _|              //",
        r"//    ___) || |___ |  _ <  \ V /   | || |___ | |___             //",
        r"//   |____/ |_____||_| \_\  \_/   |___|\____||_____|            //",
        r"//                                                              //",
        r"//////////////////////////////////////////////////////////////////"
    ]
    # Vertical color gradient (Purple -> Cyan -> Blue -> Purple)
    colors = [PURPLE, PURPLE, MAGENTA, MAGENTA, CYAN, CYAN, BLUE, BLUE, GREEN, GREEN,
              YELLOW, YELLOW, MAGENTA, MAGENTA, CYAN, CYAN, BLUE, PURPLE, PURPLE]
    for line, color in zip(lines, colors):
        print(f"{color}{BOLD}{line}{RESET}")
    print()


def prompt_email() -> str:
    """Prompt the user to enter their email address with input validation."""
    while True:
        print_header()
        print(f"{BOLD}First-Time Setup: Sales Account Mapping{RESET}")
        print("Please enter your active Sales Email ID (must end with @ats-group.com).")
        print("This will register this machine to your account.\n")
        
        email = input(f"» {BOLD}Email ID:{RESET} ").strip()
        
        # Enforce @ats-group.com suffix strictly
        if re.match(r"^[^@]+@ats-group\.com$", email.lower()):
            # Save it to .env
            _save_email_to_env(email)
            print(f"\n{GREEN}[OK] Email verified and saved! Starting Sales Agent...{RESET}")
            time.sleep(1.5)
            return email
        else:
            print(f"\n{RED}[ERROR] Invalid email address. Suffix must strictly be @ats-group.com.{RESET}")
            time.sleep(2)
            print(CLEAR_SCREEN, end="")


def prompt_initial_import_scope() -> dict:
    """Prompt the user to configure the scope of the first-time email import."""
    while True:
        print_header()
        print(f"{BOLD}First-Time Setup: Configure Initial Email Import Scope{RESET}")
        print("Please choose how the agent should perform the initial scan of your Inbox.")
        print("This scope applies ONLY to the very first scan to populate your local database.\n")
        print(f" {BOLD}1) Custom Count{RESET}   - Scan a specific number of latest emails (e.g. 500)")
        print(f" {BOLD}2) By Start Date{RESET}  - Scan all emails received on or after a date (DDMMYY)")
        print(f" {BOLD}3) All Emails{RESET}     - Scan the entire Inbox (Warning: may take time if inbox is huge)\n")
        
        choice = input(f"» {BOLD}Enter choice (1, 2, or 3):{RESET} ").strip()
        
        if choice == "1":
            print()
            count_str = input(f"» {BOLD}Enter number of latest emails to scan:{RESET} ").strip()
            if count_str.isdigit() and int(count_str) > 0:
                val = int(count_str)
                print(f"\n{GREEN}[OK] Configured to scan the latest {val} emails on first run.{RESET}")
                time.sleep(1.5)
                return {"mode": "count", "value": str(val)}
            else:
                print(f"\n{RED}[ERROR] Invalid count. Please enter a positive integer.{RESET}")
                time.sleep(1.5)
                print(CLEAR_SCREEN, end="")
        elif choice == "2":
            print()
            date_str = input(f"» {BOLD}Enter start date (DDMMYY, e.g. 150626 for June 15, 2026):{RESET} ").strip()
            if len(date_str) == 6 and date_str.isdigit():
                try:
                    time_parsed = datetime.strptime(date_str, "%d%m%y")
                    print(f"\n{GREEN}[OK] Configured to scan emails starting from {time_parsed.strftime('%Y-%m-%d')}.{RESET}")
                    time.sleep(1.5)
                    return {"mode": "date", "value": date_str}
                except ValueError:
                    pass
            print(f"\n{RED}[ERROR] Invalid date format. Please use DDMMYY.{RESET}")
            time.sleep(1.5)
            print(CLEAR_SCREEN, end="")
        elif choice == "3":
            print(f"\n{GREEN}[OK] Configured to scan all emails in your Inbox.{RESET}")
            time.sleep(1.5)
            return {"mode": "all", "value": "all"}
        else:
            print(f"\n{RED}[ERROR] Invalid choice. Please select 1, 2, or 3.{RESET}")
            time.sleep(1.5)
            print(CLEAR_SCREEN, end="")


def _save_email_to_env(email: str):
    """Save the monitored email directly into the .env file."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    
    # Read existing content
    content = ""
    if env_path.exists():
        content = env_path.read_text()

    # Replace or append MONITORED_EMAIL
    if "MONITORED_EMAIL=" in content:
        content = re.sub(r"MONITORED_EMAIL=.*", f"MONITORED_EMAIL={email}", content)
    else:
        content += f"\nMONITORED_EMAIL={email}\n"
        
    env_path.write_text(content.strip() + "\n")


class Dashboard:
    def __init__(self, monitored_email: str):
        self.monitored_email = monitored_email
        self.checkpoints = {
            "env": {"status": "loading", "label": "Environment Configuration"},
            "db": {"status": "loading", "label": "SQLite Deduplication Database"},
            "outlook": {"status": "loading", "label": "Outlook Desktop App Link"},
            "poller": {"status": "loading", "label": "Interception Loop Status"},
        }
        self.logs = []
        self.tui_logs = []
        self.view = "main"  # "main", "diagnostics", or "logs"
        
        # Local agent metrics
        self.emails_checked = 0
        self.rfqs_detected = 0
        self.uploads_success = 0
        self.last_scanned = "Never"
        self.last_synced = "Never"
        
        # Last Ingested Email Metadata
        self.last_email_sender = "N/A"
        self.last_email_subject = "N/A"
        self.last_email_time = "N/A"
        self.last_email_attachments = "None"
        self.last_email_attachment_count = 0
        self.last_email_attachment_types = "None"
        
        # Remote central server stats
        self.server_stats = {"total_emails": "N/A", "total_attachments": "N/A", "storage_bytes": 0}
        
        self.is_paused = False
        self.is_stopped = False
        self.trigger_scan = False
        self.seconds_remaining = 60
        self.heartbeat_tick = 0
        
        self.start_server_stats_poller()
        self.start_keyboard_listener()

    def update_checkpoint(self, name: str, status: str):
        """Set checkpoint status: 'ok', 'failed', 'loading', 'warning', 'idle', 'paused', 'stopped'."""
        if name in self.checkpoints:
            self.checkpoints[name]["status"] = status
            self.draw()

    def add_system_log(self, message: str):
        """Append a loguru system log message to the memory buffer."""
        clean_msg = message.strip()
        if clean_msg:
            self.tui_logs.append(clean_msg)
            if len(self.tui_logs) > 100:
                self.tui_logs.pop(0)
            if self.view == "logs":
                self.draw()

    def add_log(self, status_char: str, message: str):
        """Add message to the live scroll view.
        status_char: 'G' (green), 'B' (blue), 'Y' (yellow), 'R' (red), 'I' (info)
        """
        timestamp = time.strftime("%H:%M:%S")
        if status_char == "G":
            prefix = f"{BRIGHT_GREEN}●{RESET}"
        elif status_char == "B":
            prefix = f"{BRIGHT_BLUE}●{RESET}"
        elif status_char == "Y":
            prefix = f"{BRIGHT_YELLOW}●{RESET}"
        elif status_char == "R":
            prefix = f"{BRIGHT_RED}●{RESET}"
        else:
            prefix = f"{DARK_GRAY}●{RESET}"
            
        self.logs.append(f"[{timestamp}] {prefix} {message}")
        if len(self.logs) > 6:
            self.logs.pop(0)
        self.draw()

    def start_server_stats_poller(self):
        """Poll the remote central server for global stats in a background thread."""
        def poll():
            url = settings.API_INGEST_URL.replace("/emails/submit", "/stats")
            while True:
                try:
                    res = requests.get(url, timeout=3)
                    if res.status_code == 200:
                        self.server_stats = res.json()
                    else:
                        self.server_stats = {"total_emails": "Err", "total_attachments": "Err", "storage_bytes": 0}
                except Exception:
                    self.server_stats = {"total_emails": "Offline", "total_attachments": "Offline", "storage_bytes": 0}
                time.sleep(10)
        t = threading.Thread(target=poll, daemon=True)
        t.start()

    def start_keyboard_listener(self):
        """Start standard Windows non-blocking key listener in a background thread."""
        def loop():
            while True:
                if msvcrt:
                    if msvcrt.kbhit():
                        ch = msvcrt.getch()
                        # Ctrl+Q is \x11, Ctrl+Z is \x1a
                        # Ctrl+P is \x10, Ctrl+S is \x13, Ctrl+R is \x12
                        if ch == b'\x11':
                            sys.stdout.write(CLEAR_SCREEN)
                            sys.stdout.flush()
                            print(f"\n{RED}Exiting Sales Agent gracefully...{RESET}\n")
                            os._exit(0)
                        elif ch == b'\x1a': # Ctrl+Z
                            if self.view == "diagnostics":
                                self.view = "main"
                            else:
                                self.view = "diagnostics"
                            self.draw()
                        elif ch == b'\x0c': # Ctrl+L
                            if self.view == "logs":
                                self.view = "main"
                            else:
                                self.view = "logs"
                            self.draw()
                        elif ch == b'\x10':  # Ctrl+P: Pause / Resume
                            if not self.is_stopped:
                                self.is_paused = not self.is_paused
                                if self.is_paused:
                                    self.add_log("Y", "Scanning paused. Press Ctrl+P to resume.")
                                    self.update_checkpoint("poller", "paused")
                                else:
                                    self.add_log("G", "Scanning resumed.")
                                    self.update_checkpoint("poller", "ok")
                                    self.trigger_scan = True
                            else:
                                self.add_log("R", "Scanner is stopped. Press Ctrl+R to restart/force scan.")
                        elif ch == b'\x13':  # Ctrl+S: Stop
                            if not self.is_stopped:
                                self.is_stopped = True
                                self.is_paused = False
                                self.add_log("R", "Scanning stopped completely. Press Ctrl+R to restart.")
                                self.update_checkpoint("poller", "stopped")
                        elif ch == b'\x12':  # Ctrl+R: Restart / Force Scan
                            self.is_stopped = False
                            self.is_paused = False
                            self.trigger_scan = True
                            self.add_log("G", "Scanner restarted / manual scan forced.")
                            self.update_checkpoint("poller", "ok")
                time.sleep(0.1)
        t = threading.Thread(target=loop, daemon=True)
        t.start()

    def toggle_view(self):
        self.view = "diagnostics" if self.view == "main" else "main"
        self.draw()

    def draw(self):
        """Redraw the terminal screen with either the main view or diagnostics view."""
        if getattr(self, "_last_drawn_view", None) != self.view:
            sys.stdout.write(CLEAR_SCREEN)
            self._last_drawn_view = self.view
        sys.stdout.write(CURSOR_HOME)
        
        current_time = time.strftime("%H:%M:%S")
        spin_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        spinner_char = f"{BRIGHT_CYAN}{spin_chars[self.heartbeat_tick % len(spin_chars)]}{RESET}"
        self.heartbeat_tick += 1
        
        if self.view == "main":
            # --- MAIN LOG VIEW ---
            # Header Box (unified 70 columns inside)
            header_content = pad_line(f"            {spinner_char}  {BOLD}{WHITE}RAGNAROK SALES AGENT {BRIGHT_GREEN}● ACTIVE{RESET}  {spinner_char}", "", 70)
            print(f"{CYAN}{BOLD}╭{'─' * 70}╮{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{header_content}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}╰{'─' * 70}╯{RESET}")
            
            # Connection Profile & Status Box
            print(make_top_border("Connection Profile & Status", 70, CYAN))
            p1 = pad_line(f"  {BRIGHT_CYAN}●{RESET} Account Email : {self.monitored_email}", "", 70)
            server_total = self.server_stats.get("total_emails", "N/A")
            server_host = settings.API_INGEST_URL.split("/api")[0]
            p3 = pad_line(f"  {BRIGHT_CYAN}●{RESET} Central Server : {server_host} (Total Ingested: {server_total})", "", 70)
            print(f"{CYAN}{BOLD}│{RESET}{p1}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{p3}{CYAN}{BOLD}│{RESET}")
            
            print(make_middle_divider("Checkpoints", 70, CYAN))
            
            cp_env = format_checkpoint_item("Env Config", self.checkpoints["env"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            cp_db = format_checkpoint_item("SQLite DB", self.checkpoints["db"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            cp_out = format_checkpoint_item("Outlook App", self.checkpoints["outlook"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            cp_poll = format_checkpoint_item("Sync Loop", self.checkpoints["poller"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            
            line_cp1 = pad_line(f"  {cp_env}", f"{cp_db}  ", 70)
            line_cp2 = pad_line(f"  {cp_out}", f"{cp_poll}  ", 70)
            print(f"{CYAN}{BOLD}│{RESET}{line_cp1}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{line_cp2}{CYAN}{BOLD}│{RESET}")
            print(make_bottom_border(70, CYAN))
            
            # Get SQLite counts
            local_stats = get_stats()
            
            # Format scanner status
            status_raw = "ACTIVE"
            if self.is_paused:
                status_raw = "PAUSED"
            elif self.is_stopped:
                status_raw = "STOPPED"
                
            if status_raw == "ACTIVE":
                status_colored = f"{BRIGHT_GREEN}{BOLD}ACTIVE{RESET}"
            elif status_raw == "PAUSED":
                status_colored = f"{BRIGHT_YELLOW}{BOLD}PAUSED{RESET}"
            else:
                status_colored = f"{BRIGHT_RED}{BOLD}STOPPED{RESET}"

            today_str = f"{local_stats['today']}"
            yesterday_str = f"{local_stats['yesterday']}"
            week_str = f"{local_stats['week']}"

            # Metrics Box (Split 32 and 37 inside columns -> 32 + 1 + 37 = 70 inside width)
            print(make_split_top_border(32, 37, BLUE))
            header_left = pad_line(f" {BOLD}EMAIL SYNC STATS{RESET}", "", 32)
            header_right = pad_line(f" {BOLD}SCANNER ACTIVITY DETAILS{RESET}", "", 37)
            print(f"{BLUE}{BOLD}│{RESET}{header_left}{BLUE}{BOLD}│{RESET}{header_right}{BLUE}{BOLD}│{RESET}")
            
            print(make_split_middle_divider(32, 37, BLUE))
            
            stat_today = pad_line("  Today     :", f"{BRIGHT_GREEN}{today_str}{RESET}     ", 32)
            stat_yesterday = pad_line("  Yesterday :", f"{yesterday_str}      ", 32)
            stat_week = pad_line("  This Week :", f"{BRIGHT_CYAN}{week_str}{RESET}     ", 32)
            
            act_scan = pad_line("  Last Scan :", f"{self.last_scanned:<19}", 37)
            act_sync = pad_line("  Last Sync :", f"{self.last_synced:<19}", 37)
            act_status = pad_line("  Status    :", f"{status_colored:<28}", 37)
            
            print(f"{BLUE}{BOLD}│{RESET}{stat_today}{BLUE}{BOLD}│{RESET}{act_scan}{BLUE}{BOLD}│{RESET}")
            print(f"{BLUE}{BOLD}│{RESET}{stat_yesterday}{BLUE}{BOLD}│{RESET}{act_sync}{BLUE}{BOLD}│{RESET}")
            print(f"{BLUE}{BOLD}│{RESET}{stat_week}{BLUE}{BOLD}│{RESET}{act_status}{BLUE}{BOLD}│{RESET}")
            
            print(make_split_bottom_border(32, 37, BLUE))
            
            # Last Ingested Email Details Box (unified 70 inside width)
            print(make_top_border("Last Ingested Email From Outlook", 70, GREEN))
            p_time = pad_line(f"  {BRIGHT_GREEN}●{RESET} Received Time : {self.last_email_time}", "", 70)
            p_sender = pad_line(f"  {BRIGHT_GREEN}●{RESET} Sender Name   : {self.last_email_sender}", "", 70)
            p_subject = pad_line(f"  {BRIGHT_GREEN}●{RESET} Subject       : {self.last_email_subject}", "", 70)
            p_attach = pad_line(f"  {BRIGHT_GREEN}●{RESET} Attachments   : {self.last_email_attachments}", f"({self.last_email_attachment_count} files - {self.last_email_attachment_types})  ", 70)
            print(f"{GREEN}{BOLD}│{RESET}{p_time}{GREEN}{BOLD}│{RESET}")
            print(f"{GREEN}{BOLD}│{RESET}{p_sender}{GREEN}{BOLD}│{RESET}")
            print(f"{GREEN}{BOLD}│{RESET}{p_subject}{GREEN}{BOLD}│{RESET}")
            print(f"{GREEN}{BOLD}│{RESET}{p_attach}{GREEN}{BOLD}│{RESET}")
            print(make_bottom_border(70, GREEN))

            # Rendering countdown bar or paused/stopped status inside a yellow-bordered box of width 70
            if not self.is_paused and not self.is_stopped:
                rem = self.seconds_remaining
                total = settings.CHECK_INTERVAL
                if rem < 0: rem = 0
                if rem > total: rem = total
                ratio = rem / total
                
                bar = make_gradient_bar(ratio, 35)
                status_lbl = "Auto-Scan Idle" if rem > 40 else ("Scanning Soon" if rem > 15 else "Scan Imminent")
                lbl_color = BRIGHT_GREEN if rem > 40 else (BRIGHT_CYAN if rem > 15 else BRIGHT_RED)
                
                timer_text = pad_line(f"  {BRIGHT_GREEN}●{RESET} {lbl_color}{BOLD}{status_lbl:<15}{RESET} {rem:>2}s {bar}", "", 70)
            elif self.is_paused:
                timer_text = pad_line(f"  {BRIGHT_YELLOW}●{RESET}  {BRIGHT_YELLOW}{BOLD}Scanner is PAUSED{RESET} (Press {CYAN}Ctrl+P{RESET} to resume)", "", 70)
            else:
                timer_text = pad_line(f"  {BRIGHT_RED}●{RESET}  {BRIGHT_RED}{BOLD}Scanner is STOPPED{RESET} (Press {CYAN}Ctrl+R{RESET} to restart)", "", 70)
                
            print(make_top_border("Scanner Activity Status", 70, YELLOW))
            print(f"{YELLOW}{BOLD}│{RESET}{timer_text}{YELLOW}{BOLD}│{RESET}")
            print(make_bottom_border(70, YELLOW))
            
            # Activity Logs Box (unified 70 columns inside)
            print(make_top_border("Live Activity Log (Scroll)", 70, CYAN))
            if not self.logs:
                line_content = pad_line("  (Waiting for incoming emails...)", "", 70)
                print(f"{CYAN}{BOLD}│{RESET}{line_content}{CYAN}{BOLD}│{RESET}")
                for _ in range(5):
                    print(f"{CYAN}{BOLD}│{RESET}{' ' * 70}{CYAN}{BOLD}│{RESET}")
            else:
                display_logs = self.logs[-6:]
                while len(display_logs) < 6:
                    display_logs.insert(0, "")
                
                for log in display_logs:
                    if not log:
                        print(f"{CYAN}{BOLD}│{RESET}{' ' * 70}{CYAN}{BOLD}│{RESET}")
                    else:
                        line_content = pad_line("  " + log, "", 70)
                        print(f"{CYAN}{BOLD}│{RESET}{line_content}{CYAN}{BOLD}│{RESET}")
            print(make_bottom_border(70, CYAN))
            
            # Footer
            print(f" [Ctrl+Z] Diagnostics  [Ctrl+L] System Logs   [Ctrl+P] Pause/Resume")
            print(f" [Ctrl+S] Stop         [Ctrl+R] Force Scan    [Ctrl+Q] Quit")
            
        elif self.view == "logs":
            # --- SYSTEM LOGS VIEW ---
            print(f"{MAGENTA}{BOLD}======================================================================{RESET}\033[K")
            print(f"{MAGENTA}{BOLD}  RAGNAROK LIVE SYSTEM LOGS (Press Ctrl+L to return to Dashboard)     {RESET}\033[K")
            print(f"{MAGENTA}{BOLD}======================================================================{RESET}\033[K\n")
            
            # Print latest 25 log lines
            log_slice = self.tui_logs[-25:]
            while len(log_slice) < 25:
                log_slice.insert(0, "")
                
            for log in log_slice:
                print(f"{log}\033[K")
                
            print(f"\n{MAGENTA}{BOLD}======================================================================{RESET}\033[K")
            print(f" [Ctrl+L] Back to Dashboard   [Ctrl+Q] Quit\033[K")
            print(f"{MAGENTA}{BOLD}======================================================================{RESET}\033[K")
            
        else:
            # --- DIAGNOSTICS VIEW ---
            header_content = pad_line(f"               {spinner_char}  {BOLD}{WHITE}RAGNAROK TELEMETRY FLOW{RESET}  {spinner_char}", "", 70)
            print(f"{PURPLE}{BOLD}╭{'─' * 70}╮{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{header_content}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}╰{'─' * 70}╯{RESET}")
            
            # User Profile Box
            print(make_top_border("User Profile", 70, PURPLE))
            p_email = pad_line(f"  {PURPLE}●{RESET} Monitored Email : {self.monitored_email}", "", 70)
            print(f"{PURPLE}{BOLD}│{RESET}{p_email}{PURPLE}{BOLD}│{RESET}")
            print(make_bottom_border(70, PURPLE))
            
            # Local & Server metrics split box (33 + 1 + 36 = 70 inside width)
            print(make_split_top_border(33, 36, PURPLE))
            
            hdr_left = pad_line(f" {BOLD}LOCAL AGENT METRICS{RESET}", "", 33)
            hdr_right = pad_line(f" {BOLD}CENTRAL SERVER METRICS{RESET}", "", 36)
            print(f"{PURPLE}{BOLD}│{RESET}{hdr_left}{PURPLE}{BOLD}│{RESET}{hdr_right}{PURPLE}{BOLD}│{RESET}")
            
            print(make_split_middle_divider(33, 36, PURPLE))
            
            m_chk = pad_line(f"  Mails Checked: {self.emails_checked}", "", 33)
            m_rfq = pad_line(f"  RFQs Detected: {self.rfqs_detected}", "", 33)
            m_upl = pad_line(f"  API Uploads  : {self.uploads_success}", "", 33)
            
            server_state = self.server_stats.get("total_emails")
            api_reachable = isinstance(server_state, int)
            
            storage = self.server_stats.get("storage_bytes", 0)
            if isinstance(storage, int):
                storage_str = f"{storage / (1024*1024):.2f} MB"
            else:
                storage_str = "N/A"
                
            s_mail = pad_line(f"  Total DB Emails: {self.server_stats.get('total_emails', 'N/A')}", "", 36)
            s_att = pad_line(f"  Total Attachments: {self.server_stats.get('total_attachments', 'N/A')}", "", 36)
            s_size = pad_line(f"  Database Size   : {storage_str}", "", 36)
            
            print(f"{PURPLE}{BOLD}│{RESET}{m_chk}{PURPLE}{BOLD}│{RESET}{s_mail}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{m_rfq}{PURPLE}{BOLD}│{RESET}{s_att}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{m_upl}{PURPLE}{BOLD}│{RESET}{s_size}{PURPLE}{BOLD}│{RESET}")
            
            print(make_split_bottom_border(33, 36, PURPLE))
            
            # Connection states for diagram
            outlook_status = self.checkpoints["outlook"]["status"]
            db_status = self.checkpoints["db"]["status"]
            
            outlook_tag = get_status_tag(outlook_status)
            db_tag = get_status_tag(db_status)
            api_tag = get_status_tag("ok" if api_reachable else "failed")
            rabbitmq_tag = get_status_tag("ok" if api_reachable else "failed")
            worker_tag = get_status_tag("ok" if api_reachable else "failed")
            postgres_tag = get_status_tag("ok" if api_reachable else "failed")
            
            if self.is_paused:
                pipeline_status = f"{BRIGHT_YELLOW}PAUSED / IDLE{RESET}"
            elif self.is_stopped:
                pipeline_status = f"{BRIGHT_RED}STOPPED{RESET}"
            elif api_reachable and outlook_status == "ok":
                pipeline_status = f"{BRIGHT_GREEN}ACTIVE / HEALTHY{RESET}"
            else:
                pipeline_status = f"{BRIGHT_RED}DISRUPTED / ERROR{RESET}"
            
            def get_arrow(src_status, dst_status):
                if src_status == "ok" and dst_status == "ok":
                    return f"{BRIGHT_GREEN}──►{RESET}"
                return f"{BRIGHT_RED}──►{RESET}"
                
            def get_reverse_arrow(src_status, dst_status):
                if src_status == "ok" and dst_status == "ok":
                    return f"{BRIGHT_GREEN}◄──{RESET}"
                return f"{BRIGHT_RED}◄──{RESET}"
                
            a1 = get_arrow(outlook_status, db_status)
            a2 = get_arrow(db_status, "ok" if api_reachable else "failed")
            a3 = get_arrow("ok" if api_reachable else "failed", "ok" if api_reachable else "failed")
            
            # 70 columns inside width diagram formatting
            line1_raw = f"  Outlook {a1} SQLite {a2} Ingest API {a3} RabbitMQ"
            line1 = pad_line(f"     {line1_raw}", "", 70)
            
            line2_raw = f"  {outlook_tag}        {db_tag}    {api_tag}  {rabbitmq_tag}"
            line2 = pad_line(f"     {line2_raw}", "", 70)
            
            pg_status = "ok" if api_reachable else "failed"
            wk_status = "ok" if api_reachable else "failed"
            ar_wk_pg = get_reverse_arrow(wk_status, pg_status)
            ar_mq_wk = get_reverse_arrow("ok" if api_reachable else "failed", wk_status)
            
            v_color = BRIGHT_GREEN if (api_reachable and wk_status == "ok") else BRIGHT_RED
            
            line3 = pad_line(f"                                                    {v_color}│{RESET}", "", 70)
            
            line4_raw = f"          PostgreSQL {ar_wk_pg} Worker {v_color}{ar_mq_wk}────────┘{RESET}"
            line4 = pad_line(f"     {line4_raw}", "", 70)
            
            line5_raw = f"          {postgres_tag}      {worker_tag}"
            line5 = pad_line(f"     {line5_raw}", "", 70)
            
            line6 = pad_line(f"  Pipeline Health Status : {pipeline_status}", "", 70)
            
            # Draw pipeline flow box
            print(make_top_border("Ingestion Pipeline Diagnostics", 70, PURPLE))
            print(f"{PURPLE}{BOLD}│{RESET}{' ' * 70}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line1}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line2}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line3}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line4}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line5}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{' ' * 70}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line6}{PURPLE}{BOLD}│{RESET}")
            print(make_bottom_border(70, PURPLE))
            
            # Footer
            print(f" [Ctrl+Z] Dashboard    [Ctrl+L] System Logs   [Ctrl+P] Pause/Resume")
            print(f" [Ctrl+S] Stop         [Ctrl+R] Force Scan    [Ctrl+Q] Quit")
            
        sys.stdout.flush()


def show_progress_bar(label: str, seconds: float):
    """Draw a progress bar with loading metrics and a braille spinner."""
    width = 30
    spin_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
    steps = 100
    delay = seconds / steps
    for i in range(steps + 1):
        ratio = i / steps
        percent = int(ratio * 100)
        bar = make_gradient_bar(ratio, width)
        spinner = f"{BRIGHT_CYAN}{spin_chars[i % len(spin_chars)]}{RESET}"
        
        if ratio < 0.5:
            lbl_color = WHITE
        elif ratio < 0.8:
            lbl_color = BRIGHT_CYAN
        else:
            lbl_color = BRIGHT_GREEN
            
        sys.stdout.write(f"\r  {spinner} {lbl_color}{BOLD}{label:<35}{RESET} {bar} {lbl_color}{percent:>3}%{RESET}")
        sys.stdout.flush()
        time.sleep(delay)
    print()
