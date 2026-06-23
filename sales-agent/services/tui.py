"""Terminal User Interface (TUI) for the Windows Sales Agent.
Uses standard ANSI codes for cross-platform colors, layouts, and loaders.
"""
import os
import sys
import time
import re
import threading
import requests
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


def pad_line(left_part: str, right_part: str, total_width: int) -> str:
    """Pad the middle of a line with spaces so total width matches total_width."""
    lw = get_display_width(left_part)
    rw = get_display_width(right_part)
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
        print("Please enter your active Sales Email ID (Outlook/Gmail).")
        print("This will register this machine to your account.\n")
        
        email = input(f"» {BOLD}Email ID:{RESET} ").strip()
        
        # Simple email regex validation
        if re.match(r"^[^@]+@[^@]+\.[^@]+$", email):
            # Save it to .env
            _save_email_to_env(email)
            print(f"\n{GREEN}[OK] Email verified and saved! Starting Sales Agent...{RESET}")
            time.sleep(1.5)
            return email
        else:
            print(f"\n{RED}[ERROR] Invalid email address format. Please try again.{RESET}")
            time.sleep(2)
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
    def __init__(self, monitored_email: str, forward_email: str):
        self.monitored_email = monitored_email
        self.forward_email = forward_email
        self.checkpoints = {
            "env": {"status": "loading", "label": "Environment Configuration"},
            "db": {"status": "loading", "label": "SQLite Deduplication Database"},
            "outlook": {"status": "loading", "label": "Outlook Desktop App Link"},
            "poller": {"status": "loading", "label": "Interception Loop Status"},
        }
        self.logs = []
        self.view = "main"  # "main" or "diagnostics"
        
        # Local agent metrics
        self.emails_checked = 0
        self.rfqs_detected = 0
        self.uploads_success = 0
        self.last_scanned = "Never"
        self.last_synced = "Never"
        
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
                        elif ch == b'\x1a':
                            self.toggle_view()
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
            # Header
            print(f"{CYAN}{BOLD}╭───────────────────────────────────────────────────────────╮{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}            {spinner_char}  {BOLD}{WHITE}RAGNAROK SALES AGENT {BRIGHT_GREEN}● ACTIVE{RESET}  {spinner_char}            {CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}╰───────────────────────────────────────────────────────────╯{RESET}")
            
            # Profile & Checkpoints Box
            print(make_top_border("Connection Profile & Status", 59, CYAN))
            p1 = pad_line(f"  {BRIGHT_CYAN}●{RESET} Account Email : {self.monitored_email}", "", 59)
            p2 = pad_line(f"  {BRIGHT_CYAN}●{RESET} Forward To     : {self.forward_email}", "", 59)
            server_total = self.server_stats.get("total_emails", "N/A")
            server_host = settings.API_INGEST_URL.split("/api")[0]
            p3 = pad_line(f"  {BRIGHT_CYAN}●{RESET} Central Server : {server_host} (Total Ingested: {server_total})", "", 59)
            print(f"{CYAN}{BOLD}│{RESET}{p1}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{p2}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{p3}{CYAN}{BOLD}│{RESET}")
            
            print(make_middle_divider("Checkpoints", 59, CYAN))
            
            cp_env = format_checkpoint_item("Env Config", self.checkpoints["env"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            cp_db = format_checkpoint_item("SQLite DB", self.checkpoints["db"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            cp_out = format_checkpoint_item("Outlook App", self.checkpoints["outlook"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            cp_poll = format_checkpoint_item("Sync Loop", self.checkpoints["poller"]["status"], f"{BRIGHT_CYAN}●{RESET}")
            
            line_cp1 = f"  {cp_env}   {cp_db}  "
            line_cp2 = f"  {cp_out}   {cp_poll}  "
            print(f"{CYAN}{BOLD}│{RESET}{line_cp1}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{line_cp2}{CYAN}{BOLD}│{RESET}")
            print(make_bottom_border(59, CYAN))
            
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

            # Metrics Box
            print(make_split_top_border(23, 35, BLUE))
            header_left = pad_line(f" {BOLD}EMAIL SYNC STATS{RESET}", "", 23)
            header_right = pad_line(f" {BOLD}SCANNER ACTIVITY DETAILS{RESET}", "", 35)
            print(f"{BLUE}{BOLD}│{RESET}{header_left}{BLUE}{BOLD}│{RESET}{header_right}{BLUE}{BOLD}│{RESET}")
            
            print(make_split_middle_divider(23, 35, BLUE))
            
            stat_today = pad_line("  Today     :", f"{BRIGHT_GREEN}{today_str}{RESET}     ", 23)
            stat_yesterday = pad_line("  Yesterday :", f"{yesterday_str}      ", 23)
            stat_week = pad_line("  This Week :", f"{BRIGHT_CYAN}{week_str}{RESET}     ", 23)
            
            act_scan = pad_line("  Last Scan :", f"{self.last_scanned:<19}", 35)
            act_sync = pad_line("  Last Sync :", f"{self.last_synced:<19}", 35)
            act_status = pad_line("  Status    :", f"{status_colored:<28}", 35)
            
            print(f"{BLUE}{BOLD}│{RESET}{stat_today}{BLUE}{BOLD}│{RESET}{act_scan}{BLUE}{BOLD}│{RESET}")
            print(f"{BLUE}{BOLD}│{RESET}{stat_yesterday}{BLUE}{BOLD}│{RESET}{act_sync}{BLUE}{BOLD}│{RESET}")
            print(f"{BLUE}{BOLD}│{RESET}{stat_week}{BLUE}{BOLD}│{RESET}{act_status}{BLUE}{BOLD}│{RESET}")
            
            print(make_split_bottom_border(23, 35, BLUE))
            
            # Rendering countdown bar or paused/stopped status
            if not self.is_paused and not self.is_stopped:
                rem = self.seconds_remaining
                total = settings.CHECK_INTERVAL
                if rem < 0: rem = 0
                if rem > total: rem = total
                ratio = rem / total
                
                bar = make_gradient_bar(ratio, 30)
                status_lbl = "Auto-Scan Idle" if rem > 40 else ("Scanning Soon" if rem > 15 else "Scan Imminent")
                lbl_color = BRIGHT_GREEN if rem > 40 else (BRIGHT_CYAN if rem > 15 else BRIGHT_RED)
                
                timer_text = pad_line(f"  {BRIGHT_GREEN}●{RESET} {lbl_color}{BOLD}{status_lbl:<15}{RESET} {rem:>2}s {bar}", "", 59)
                print(f"{timer_text}")
            elif self.is_paused:
                p_text = pad_line(f"  {BRIGHT_YELLOW}●{RESET}  {BRIGHT_YELLOW}{BOLD}Scanner is PAUSED{RESET} (Press {CYAN}Ctrl+P{RESET} to resume)", "", 59)
                print(f"{p_text}")
            else:
                s_text = pad_line(f"  {BRIGHT_RED}●{RESET}  {BRIGHT_RED}{BOLD}Scanner is STOPPED{RESET} (Press {CYAN}Ctrl+R{RESET} to restart)", "", 59)
                print(f"{s_text}")
                
            print(f"{DARK_GRAY}─────────────────────────────────────────────────────────────{RESET}")
            
            # Activity Logs Box
            print(make_top_border("Live Activity Log (Scroll)", 59, CYAN))
            if not self.logs:
                line_content = pad_line("  (Waiting for incoming emails...)", "", 59)
                print(f"{CYAN}{BOLD}│{RESET}{line_content}{CYAN}{BOLD}│{RESET}")
                for _ in range(5):
                    print(f"{CYAN}{BOLD}│{RESET}{' ' * 59}{CYAN}{BOLD}│{RESET}")
            else:
                display_logs = self.logs[-6:]
                while len(display_logs) < 6:
                    display_logs.insert(0, "")
                
                for log in display_logs:
                    if not log:
                        print(f"{CYAN}{BOLD}│{RESET}{' ' * 59}{CYAN}{BOLD}│{RESET}")
                    else:
                        line_content = pad_line("  " + log, "", 59)
                        print(f"{CYAN}{BOLD}│{RESET}{line_content}{CYAN}{BOLD}│{RESET}")
            print(make_bottom_border(59, CYAN))
            
            # Footer
            print(f" [Ctrl+Z] Diagnostics  [Ctrl+P] Pause/Resume  [Ctrl+S] Stop")
            print(f" [Ctrl+R] Force Scan   [Ctrl+Q] Quit")
            
        else:
            # --- DIAGNOSTICS VIEW ---
            print(f"{PURPLE}{BOLD}╭───────────────────────────────────────────────────────────╮{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}               {spinner_char}  {BOLD}{WHITE}RAGNAROK TELEMETRY FLOW{RESET}  {spinner_char}               {PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}╰───────────────────────────────────────────────────────────╯{RESET}")
            
            # User Profile Box
            print(make_top_border("User Profile", 59, PURPLE))
            p_email = pad_line(f"  {BRIGHT_PURPLE}●{RESET} Monitored Email : {self.monitored_email}", "", 59)
            print(f"{PURPLE}{BOLD}│{RESET}{p_email}{PURPLE}{BOLD}│{RESET}")
            print(make_bottom_border(59, PURPLE))
            
            # Local & Server metrics split box
            print(make_split_top_border(28, 30, PURPLE))
            
            hdr_left = pad_line(f" {BOLD}LOCAL AGENT METRICS{RESET}", "", 28)
            hdr_right = pad_line(f" {BOLD}CENTRAL SERVER METRICS{RESET}", "", 30)
            print(f"{PURPLE}{BOLD}│{RESET}{hdr_left}{PURPLE}{BOLD}│{RESET}{hdr_right}{PURPLE}{BOLD}│{RESET}")
            
            print(make_split_middle_divider(28, 30, PURPLE))
            
            m_chk = pad_line(f"  Mails Checked: {self.emails_checked}", "", 28)
            m_rfq = pad_line(f"  RFQs Detected: {self.rfqs_detected}", "", 28)
            m_upl = pad_line(f"  API Uploads  : {self.uploads_success}", "", 28)
            
            server_state = self.server_stats.get("total_emails")
            api_reachable = isinstance(server_state, int)
            
            storage = self.server_stats.get("storage_bytes", 0)
            if isinstance(storage, int):
                storage_str = f"{storage / (1024*1024):.2f} MB"
            else:
                storage_str = "N/A"
                
            s_mail = pad_line(f"  Total DB Emails: {self.server_stats.get('total_emails', 'N/A')}", "", 30)
            s_att = pad_line(f"  Total Attachments: {self.server_stats.get('total_attachments', 'N/A')}", "", 30)
            s_size = pad_line(f"  Database Size   : {storage_str}", "", 30)
            
            print(f"{PURPLE}{BOLD}│{RESET}{m_chk}{PURPLE}{BOLD}│{RESET}{s_mail}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{m_rfq}{PURPLE}{BOLD}│{RESET}{s_att}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{m_upl}{PURPLE}{BOLD}│{RESET}{s_size}{PURPLE}{BOLD}│{RESET}")
            
            print(make_split_bottom_border(28, 30, PURPLE))
            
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
            
            line1 = "       Outlook " + a1 + " SQLite " + a2 + " Ingest API " + a3 + " RabbitMQ      "
            
            line2 = "      " + outlook_tag + "          " + db_tag + "      " + api_tag + "    " + rabbitmq_tag + " "
            
            pg_status = "ok" if api_reachable else "failed"
            wk_status = "ok" if api_reachable else "failed"
            ar_wk_pg = get_reverse_arrow(wk_status, pg_status)
            ar_mq_wk = get_reverse_arrow("ok" if api_reachable else "failed", wk_status)
            
            v_color = BRIGHT_GREEN if (api_reachable and wk_status == "ok") else BRIGHT_RED
            line3 = " " * 53 + v_color + "│" + RESET + "     "
            
            line4 = " " * 13 + "PostgreSQL " + ar_wk_pg + " Worker " + v_color + ar_mq_wk + "────────┘" + RESET + "            "
            
            line5 = " " * 14 + postgres_tag + "      " + worker_tag + "                       "
            
            line6 = pad_line(f"  Pipeline Health Status : {pipeline_status}", "", 59)
            
            # Draw pipeline flow box
            print(make_top_border("Ingestion Pipeline Diagnostics", 59, PURPLE))
            print(f"{PURPLE}{BOLD}│{RESET}{' ' * 59}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line1}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line2}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line3}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line4}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line5}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{' ' * 59}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{line6}{PURPLE}{BOLD}│{RESET}")
            print(make_bottom_border(59, PURPLE))
            
            # Footer
            print(f" [Ctrl+Z] Log View     [Ctrl+P] Pause/Resume  [Ctrl+S] Stop")
            print(f" [Ctrl+R] Force Scan   [Ctrl+Q] Quit")
            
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
