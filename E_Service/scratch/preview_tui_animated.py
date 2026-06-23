import sys
import time
import re
import threading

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

# Emojis/symbols
DOT_GREEN = f"{BRIGHT_GREEN}●{RESET}"
DOT_RED = f"{BRIGHT_RED}●{RESET}"
DOT_YELLOW = f"{BRIGHT_YELLOW}●{RESET}"
DOT_BLUE = f"{BRIGHT_BLUE}●{RESET}"


def strip_ansi(text: str) -> str:
    ansi_escape = re.compile(r'\x1b\[[0-9;]*[a-zA-Z]')
    return ansi_escape.sub('', text)


def get_display_width(text: str) -> int:
    plain = strip_ansi(text)
    width = 0
    for char in plain:
        o = ord(char)
        # Handle wide unicode emojis and CJK
        if (0x1F300 <= o <= 0x1F9FF) or (0x2600 <= o <= 0x27BF) or (0x2300 <= o <= 0x23FF) or (0x2B50 <= o <= 0x2B55):
            width += 2
        elif 0x4E00 <= o <= 0x9FFF:
            width += 2
        else:
            width += 1
    return width


def pad_line(left_part: str, right_part: str, total_width: int) -> str:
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


def format_checkpoint_item(label: str, status: str, emoji: str) -> str:
    badge = get_status_tag(status)
    padding_len = 12 - len(label)
    label_padded = label + " " * padding_len
    return f"{emoji} {label_padded} : {badge}"


class MockDashboard:
    def __init__(self):
        self.monitored_email = "karan.jadhav@ats-group.com"
        self.forward_email = "atsit17@gmail.com"
        self.checkpoints = {
            "env": {"status": "ok", "label": "Env Config"},
            "db": {"status": "ok", "label": "SQLite DB"},
            "outlook": {"status": "ok", "label": "Outlook App"},
            "poller": {"status": "loading", "label": "Sync Loop"},
        }
        self.logs = [
            "[12:50:01] 🟢 Ingestion cycle complete. 0 new RFQs found.",
            "[12:51:00] 🔵 Uploading email to API server...",
            "[12:51:02] 🟢 Upload successful. Database synced.",
        ]
        self.view = "main"
        self.emails_checked = 145
        self.rfqs_detected = 4
        self.uploads_success = 4
        self.last_scanned = "2026-06-15 12:51:00"
        self.last_synced = "2026-06-15 12:51:02"
        self.server_stats = {
            "total_emails": 12,
            "total_attachments": 9,
            "storage_bytes": 6224410
        }
        self.is_paused = False
        self.is_stopped = False
        self.seconds_remaining = 60
        self.heartbeat_tick = 0

    def draw(self):
        sys.stdout.write(CURSOR_HOME)
        spin_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        spinner_char = f"{BRIGHT_CYAN}{spin_chars[self.heartbeat_tick % len(spin_chars)]}{RESET}"
        self.heartbeat_tick += 1
        
        current_time = time.strftime("%H:%M:%S")
        
        if self.view == "main":
            # --- HEADER ---
            print(f"{CYAN}{BOLD}╭───────────────────────────────────────────────────────────╮{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}            {spinner_char}  {BOLD}{WHITE}RAGNAROK SALES AGENT {BRIGHT_GREEN}● ACTIVE{RESET}  {spinner_char}            {CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}╰───────────────────────────────────────────────────────────╯{RESET}")
            
            # --- CONNECTION PROFILE & CHECKPOINTS ---
            print(make_top_border("Connection Profile & Status", 59, CYAN))
            
            p1 = pad_line(f"  👤 Account Email : {self.monitored_email}", "", 59)
            p2 = pad_line(f"  ➡️ Forward To     : {self.forward_email}", "", 59)
            print(f"{CYAN}{BOLD}│{RESET}{p1}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{p2}{CYAN}{BOLD}│{RESET}")
            
            print(make_middle_divider("Checkpoints", 59, CYAN))
            
            # Draw checkpoints double column
            cp_env = format_checkpoint_item("Env Config", self.checkpoints["env"]["status"], "⚙️")
            cp_db = format_checkpoint_item("SQLite DB", self.checkpoints["db"]["status"], "💾")
            cp_out = format_checkpoint_item("Outlook App", self.checkpoints["outlook"]["status"], "📧")
            cp_poll = format_checkpoint_item("Sync Loop", self.checkpoints["poller"]["status"], "🔄")
            
            line_cp1 = f"  {cp_env}   {cp_db}  "
            line_cp2 = f"  {cp_out}   {cp_poll}  "
            print(f"{CYAN}{BOLD}│{RESET}{line_cp1}{CYAN}{BOLD}│{RESET}")
            print(f"{CYAN}{BOLD}│{RESET}{line_cp2}{CYAN}{BOLD}│{RESET}")
            print(make_bottom_border(59, CYAN))
            
            # --- METRICS & ACTIVITY ---
            print(make_split_top_border(23, 35, BLUE))
            
            header_left = pad_line(f" {BOLD}EMAIL SYNC STATS{RESET}", "", 23)
            header_right = pad_line(f" {BOLD}SCANNER ACTIVITY DETAILS{RESET}", "", 35)
            print(f"{BLUE}{BOLD}│{RESET}{header_left}{BLUE}{BOLD}│{RESET}{header_right}{BLUE}{BOLD}│{RESET}")
            
            print(make_split_middle_divider(23, 35, BLUE))
            
            stat_today = pad_line("  Today     :", f"{BRIGHT_GREEN}12{RESET}     ", 23)
            stat_yesterday = pad_line("  Yesterday :", "0      ", 23)
            stat_week = pad_line("  This Week :", f"{BRIGHT_CYAN}12{RESET}     ", 23)
            
            act_scan = pad_line("  Last Scan :", f"{self.last_scanned:<19}", 35)
            act_sync = pad_line("  Last Sync :", f"{self.last_synced:<19}", 35)
            
            status_text = f"{BRIGHT_GREEN}{BOLD}ACTIVE{RESET}"
            act_status = pad_line("  Status    :", f"{status_text:<28}", 35)
            
            print(f"{BLUE}{BOLD}│{RESET}{stat_today}{BLUE}{BOLD}│{RESET}{act_scan}{BLUE}{BOLD}│{RESET}")
            print(f"{BLUE}{BOLD}│{RESET}{stat_yesterday}{BLUE}{BOLD}│{RESET}{act_sync}{BLUE}{BOLD}│{RESET}")
            print(f"{BLUE}{BOLD}│{RESET}{stat_week}{BLUE}{BOLD}│{RESET}{act_status}{BLUE}{BOLD}│{RESET}")
            
            print(make_split_bottom_border(23, 35, BLUE))
            
            # --- COUNTDOWN TIMER ---
            rem = self.seconds_remaining
            total = 60
            ratio = rem / total
            bar = make_gradient_bar(ratio, 30)
            
            status_lbl = "Auto-Scan Idle" if rem > 40 else ("Scanning Soon" if rem > 15 else "Scan Imminent")
            lbl_color = BRIGHT_GREEN if rem > 40 else (BRIGHT_CYAN if rem > 15 else BRIGHT_RED)
            
            timer_text = pad_line(f"  ⏰ {lbl_color}{BOLD}{status_lbl:<15}{RESET} {rem:>2}s {bar}", "", 59)
            print(f"{timer_text}")
            print(f"{DARK_GRAY}─────────────────────────────────────────────────────────────{RESET}")
            
            # --- LOGS ---
            print(make_top_border("Live Activity Log (Scroll)", 59, CYAN))
            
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
            
            # --- FOOTER ---
            print(f" [Ctrl+Z] Diagnostics  [Ctrl+P] Pause/Resume  [Ctrl+S] Stop")
            print(f" [Ctrl+R] Force Scan   [Ctrl+Q] Quit")
            
        else:
            # --- DIAGNOSTICS VIEW ---
            print(f"{PURPLE}{BOLD}╭───────────────────────────────────────────────────────────╮{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}            {spinner_char}  {BOLD}{WHITE}RAGNAROK TELEMETRY FLOW{RESET}  {spinner_char}            {PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}╰───────────────────────────────────────────────────────────╯{RESET}")
            
            # Profile Box
            print(make_top_border("User Profile", 59, PURPLE))
            p_email = pad_line(f"  👤 Monitored Email : {self.monitored_email}", "", 59)
            print(f"{PURPLE}{BOLD}│{RESET}{p_email}{PURPLE}{BOLD}│{RESET}")
            print(make_bottom_border(59, PURPLE))
            
            # Double Column Metrics
            print(make_split_top_border(28, 30, PURPLE))
            
            hdr_left = pad_line(f" {BOLD}LOCAL AGENT METRICS{RESET}", "", 28)
            hdr_right = pad_line(f" {BOLD}CENTRAL SERVER METRICS{RESET}", "", 30)
            print(f"{PURPLE}{BOLD}│{RESET}{hdr_left}{PURPLE}{BOLD}│{RESET}{hdr_right}{PURPLE}{BOLD}│{RESET}")
            
            print(make_split_middle_divider(28, 30, PURPLE))
            
            m_chk = pad_line("  Mails Checked: 145", "", 28)
            m_rfq = pad_line("  RFQs Detected: 4", "", 28)
            m_upl = pad_line("  API Uploads  : 4", "", 28)
            
            s_mail = pad_line("  Total DB Emails: 12", "", 30)
            s_att = pad_line("  Total Attachments: 9", "", 30)
            s_size = pad_line("  Database Size   : 5.94 MB", "", 30)
            
            print(f"{PURPLE}{BOLD}│{RESET}{m_chk}{PURPLE}{BOLD}│{RESET}{s_mail}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{m_rfq}{PURPLE}{BOLD}│{RESET}{s_att}{PURPLE}{BOLD}│{RESET}")
            print(f"{PURPLE}{BOLD}│{RESET}{m_upl}{PURPLE}{BOLD}│{RESET}{s_size}{PURPLE}{BOLD}│{RESET}")
            
            print(make_split_bottom_border(28, 30, PURPLE))
            
            # Ingestion Flow
            outlook_status = self.checkpoints["outlook"]["status"]
            db_status = self.checkpoints["db"]["status"]
            api_reachable = True
            
            outlook_tag = get_status_tag(outlook_status)
            db_tag = get_status_tag(db_status)
            api_tag = get_status_tag("ok" if api_reachable else "failed")
            rabbitmq_tag = get_status_tag("ok" if api_reachable else "failed")
            worker_tag = get_status_tag("ok" if api_reachable else "failed")
            postgres_tag = get_status_tag("ok" if api_reachable else "failed")
            
            def get_arrow(src, dst):
                if src == "ok" and dst == "ok":
                    return f"{BRIGHT_GREEN}──►{RESET}"
                return f"{BRIGHT_RED}──►{RESET}"
                
            def get_reverse_arrow(src, dst):
                if src == "ok" and dst == "ok":
                    return f"{BRIGHT_GREEN}◄──{RESET}"
                return f"{BRIGHT_RED}◄──{RESET}"
                
            a1 = get_arrow(outlook_status, db_status)
            a2 = get_arrow(db_status, "ok" if api_reachable else "failed")
            a3 = get_arrow("ok" if api_reachable else "failed", "ok" if api_reachable else "failed")
            
            line1 = f"   📧 Outlook {a1} 💾 SQLite {a2} 📡 Ingest {a3} ✉️ RabbitMQ   "
            
            col1_tag = pad_line(f"    {outlook_tag}", "", 14)
            col3_tag = pad_line(f"   {db_tag}", "", 11)
            col5_tag = pad_line(f"   {api_tag}", "", 11)
            col7_tag = pad_line(f"    {rabbitmq_tag}", "", 14)
            line2 = f"{col1_tag}   {col3_tag}   {col5_tag}   {col7_tag}"
            
            pg_status = "ok" if api_reachable else "failed"
            wk_status = "ok" if api_reachable else "failed"
            ar_wk_pg = get_reverse_arrow(wk_status, pg_status)
            ar_mq_wk = get_reverse_arrow("ok" if api_reachable else "failed", wk_status)
            
            v_color = BRIGHT_GREEN if (api_reachable and wk_status == "ok") else BRIGHT_RED
            line3 = f"{' ' * 56}{v_color}│{RESET}  "
            
            col5 = f" {v_color}{ar_mq_wk}────────┘{RESET}  "
            line4 = f"{' ' * 17}🗄️ Postgres {ar_wk_pg} ⚙️ Worker{col5}"
            
            line5 = f"{' ' * 20}{postgres_tag}{' ' * 10}{worker_tag}{' ' * 17}"
            
            pipeline_status = f"{BRIGHT_GREEN}ACTIVE / HEALTHY{RESET}"
            line6 = pad_line(f"  Pipeline Health Status : {pipeline_status}", "", 59)
            
            print(make_top_border("Ingestion Pipeline Diagnostics", 59, PURPLE))
            print(f"{PURPLE}{BOLD}║{RESET}{' ' * 59}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{line1}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{line2}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{line3}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{line4}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{line5}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{' ' * 59}{PURPLE}{BOLD}║{RESET}")
            print(f"{PURPLE}{BOLD}║{RESET}{line6}{PURPLE}{BOLD}║{RESET}")
            print(make_bottom_border(59, PURPLE))
            
            # Footer
            print(f" [Ctrl+Z] Log View     [Ctrl+P] Pause/Resume  [Ctrl+S] Stop")
            print(f" [Ctrl+R] Force Scan   [Ctrl+Q] Quit")
            
        sys.stdout.flush()


def run_demo():
    print(CLEAR_SCREEN, end="")
    dashboard = MockDashboard()
    
    # Run the startup sequence progress bars
    print("\n--- SYSTEM STARTUP SIMULATION ---")
    width = 30
    spin_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
    
    # 1. Config Loader
    label = "Loading System Configurations..."
    for i in range(101):
        ratio = i / 100
        bar = make_gradient_bar(ratio, width)
        spinner = f"{BRIGHT_CYAN}{spin_chars[i % len(spin_chars)]}{RESET}"
        sys.stdout.write(f"\r  {spinner} {WHITE}{BOLD}{label:<35}{RESET} {bar} {BRIGHT_GREEN}{i:>3}%{RESET}")
        sys.stdout.flush()
        time.sleep(0.015)
    print()
    
    # 2. Database Loader
    label = "Initializing Local Database..."
    for i in range(101):
        ratio = i / 100
        bar = make_gradient_bar(ratio, width)
        spinner = f"{BRIGHT_CYAN}{spin_chars[i % len(spin_chars)]}{RESET}"
        sys.stdout.write(f"\r  {spinner} {WHITE}{BOLD}{label:<35}{RESET} {bar} {BRIGHT_GREEN}{i:>3}%{RESET}")
        sys.stdout.flush()
        time.sleep(0.02)
    print()
    
    # 3. Outlook Loader
    label = "Linking Microsoft Outlook COM..."
    for i in range(101):
        ratio = i / 100
        bar = make_gradient_bar(ratio, width)
        spinner = f"{BRIGHT_CYAN}{spin_chars[i % len(spin_chars)]}{RESET}"
        sys.stdout.write(f"\r  {spinner} {WHITE}{BOLD}{label:<35}{RESET} {bar} {BRIGHT_GREEN}{i:>3}%{RESET}")
        sys.stdout.flush()
        time.sleep(0.025)
    print()
    
    time.sleep(0.5)
    print(CLEAR_SCREEN, end="")
    
    # Run interactive loop animation
    for t in range(30):
        # Alternate views after 15 steps
        if t >= 15:
            dashboard.view = "diagnostics"
        else:
            dashboard.view = "main"
            
        dashboard.seconds_remaining = 60 - (t * 4)
        if dashboard.seconds_remaining < 0:
            dashboard.seconds_remaining = 0
            
        # Update checkpoint status over time
        if t % 5 == 0:
            dashboard.checkpoints["poller"]["status"] = "ok" if t % 10 == 0 else "loading"
            
        dashboard.draw()
        time.sleep(0.35)


if __name__ == "__main__":
    run_demo()
