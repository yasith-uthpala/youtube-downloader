import os
import sys
import threading
import time
import io
import re
import urllib.request
import urllib.parse
import webbrowser
from tkinter import filedialog
import customtkinter as ctk
from PIL import Image, ImageTk

# Base path handling for PyInstaller and source execution
if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

os.chdir(APP_DIR)

import ytdlp_service

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

class ModernYouTubeDownloader(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("YouTube Downloader Pro")
        self.geometry("1100x820")
        self.minsize(960, 680)
        self.configure(fg_color="#0b0f19")

        # Application State
        self.current_video_data = None
        self.active_task_id = None
        self.active_format_key = None
        self.format_states = {}
        self.active_tasks = {}  # Multi-download task registry: task_id -> task UI & state
        self.tracking_active = False
        self.custom_cookie_file = None
        self.active_download_url = None
        self.download_destination = ytdlp_service.DOWNLOADS_DIR

        # Playlist Downloader State
        self.playlist_data = None
        self.playlist_vars = {}
        self.playlist_batch_active = False

        # Universal Downloader State
        self.universal_video_data = None
        self.universal_resources = []
        self.universal_quick_map = {}
        self.universal_resource_map = {}
        self.universal_adv_visible = True

        self._build_ui()
        self.select_tab("single")

    def _build_ui(self):
        # Master Layout: Left Sidebar + Right Content Area
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0) # For persistent bottom download dock

        # ==========================================
        # LEFT SIDEBAR
        # ==========================================
        sidebar = ctk.CTkFrame(self, fg_color="#0f172a", width=220, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew", rowspan=2)
        sidebar.grid_propagate(False)

        # Brand Header
        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.pack(fill="x", padx=18, pady=(22, 20))

        logo_lbl = ctk.CTkLabel(
            brand_frame,
            text="▶  YTDL Pro",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#ef4444"
        )
        logo_lbl.pack(anchor="w")

        sub_lbl = ctk.CTkLabel(
            brand_frame,
            text="YouTube & Universal Video Downloader",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        sub_lbl.pack(anchor="w", pady=(2, 0))

        # Navigation Buttons
        self.nav_btns = {}

        nav_items = [
            ("single", "🎬  Single Downloader"),
            ("playlist", "📑  Playlist Downloader"),
            ("universal", "🌐  Universal Video Downloader"),
            ("settings", "⚙️  Settings & Privacy"),
        ]

        for tab_id, label in nav_items:
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                height=40,
                corner_radius=8,
                font=ctk.CTkFont(size=13, weight="bold"),
                fg_color="transparent",
                text_color="#cbd5e1",
                hover_color="#1e293b",
                anchor="w",
                command=lambda t=tab_id: self.select_tab(t)
            )
            btn.pack(fill="x", padx=12, pady=4)
            self.nav_btns[tab_id] = btn

        # Bottom Sidebar Action
        sidebar_bottom = ctk.CTkFrame(sidebar, fg_color="transparent")
        sidebar_bottom.pack(side="bottom", fill="x", padx=12, pady=20)

        open_dir_btn = ctk.CTkButton(
            sidebar_bottom,
            text="📁  Open Downloads",
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#1e293b",
            hover_color="#334155",
            text_color="#e2e8f0",
            anchor="center",
            command=self.open_downloads_folder
        )
        open_dir_btn.pack(fill="x")

        # ==========================================
        # RIGHT CONTENT AREA (Frames for each tab)
        # ==========================================
        self.content_area = ctk.CTkFrame(self, fg_color="#0b0f19", corner_radius=0)
        self.content_area.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self.content_area.grid_columnconfigure(0, weight=1)
        self.content_area.grid_rowconfigure(0, weight=1)

        self.frames = {
            "single": self._build_single_downloader_frame(),
            "playlist": self._build_playlist_downloader_frame(),
            "universal": self._build_universal_downloader_frame(),
            "settings": self._build_settings_frame()
        }

        # ==========================================
        # PERSISTENT MULTI-DOWNLOAD MANAGER DOCK
        # ==========================================
        self.bottom_dock = ctk.CTkFrame(self, fg_color="#0f172a", corner_radius=12, border_width=1, border_color="#334155")
        # Hidden initially; gridded dynamically when downloads start

        dock_header = ctk.CTkFrame(self.bottom_dock, fg_color="transparent")
        dock_header.pack(fill="x", padx=14, pady=(8, 4))

        dock_hl = ctk.CTkFrame(dock_header, fg_color="transparent")
        dock_hl.pack(side="left")

        ctk.CTkLabel(
            dock_hl,
            text="📥  Active Downloads",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#ffffff"
        ).pack(side="left", padx=(0, 8))

        self.dock_count_lbl = ctk.CTkLabel(
            dock_hl,
            text="0 active",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        self.dock_count_lbl.pack(side="left")

        dock_hr = ctk.CTkFrame(dock_header, fg_color="transparent")
        dock_hr.pack(side="right")

        self.dock_clear_btn = ctk.CTkButton(
            dock_hr,
            text="Clear Finished",
            width=95,
            height=26,
            font=ctk.CTkFont(size=10),
            fg_color="#1e293b",
            hover_color="#334155",
            command=self._clear_completed_dock_tasks
        )
        self.dock_clear_btn.pack(side="left", padx=(0, 6))

        self.dock_open_folder_btn = ctk.CTkButton(
            dock_hr,
            text="📁 Open Folder",
            width=90,
            height=26,
            font=ctk.CTkFont(size=10),
            fg_color="#1e293b",
            hover_color="#334155",
            command=self.open_downloads_folder
        )
        self.dock_open_folder_btn.pack(side="left", padx=(0, 6))

        self.dock_close_btn = ctk.CTkButton(
            dock_hr,
            text="✕",
            width=26,
            height=26,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="transparent",
            hover_color="#334155",
            text_color="#94a3b8",
            command=lambda: self.bottom_dock.grid_forget()
        )
        self.dock_close_btn.pack(side="left")

        # Scrollable container for concurrent download cards
        self.dock_tasks_scroll = ctk.CTkScrollableFrame(self.bottom_dock, fg_color="transparent", height=125)
        self.dock_tasks_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        # Backward-compatibility fallback widgets so any direct references don't fail
        self.dock_title_lbl = ctk.CTkLabel(self.bottom_dock, text="")
        self.dock_percent_lbl = ctk.CTkLabel(self.bottom_dock, text="")
        self.dock_progress = ctk.CTkProgressBar(self.bottom_dock)
        self.dock_status_lbl = ctk.CTkLabel(self.bottom_dock, text="")
        self.dock_cancel_btn = ctk.CTkButton(self.bottom_dock, text="", command=self.cancel_active_download)
        self.dock_browser_btn = ctk.CTkButton(self.bottom_dock, text="", command=self.open_active_in_browser)

    def open_active_in_browser(self):
        if self.active_download_url:
            webbrowser.open(self.active_download_url)

    def select_tab(self, tab_name):
        for t_id, frame in self.frames.items():
            frame.grid_forget()
            self.nav_btns[t_id].configure(fg_color="transparent", text_color="#cbd5e1")

        self.frames[tab_name].grid(row=0, column=0, sticky="nsew")
        self.nav_btns[tab_name].configure(fg_color="#ef4444", text_color="#ffffff")

    # ==========================================
    # TAB 1: SINGLE VIDEO DOWNLOADER
    # ==========================================
    def _build_single_downloader_frame(self):
        container = ctk.CTkScrollableFrame(self.content_area, fg_color="transparent")

        # Top Privacy Pill
        privacy_pill = ctk.CTkFrame(container, fg_color="#064e3b", corner_radius=8, height=34)
        privacy_pill.pack(fill="x", padx=16, pady=(14, 10))
        ctk.CTkLabel(
            privacy_pill,
            text="🛡️  Safe Anonymous Mode Active: Zero browser access, pure privacy.",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#6ee7b7"
        ).pack(side="left", padx=12, pady=6)

        # Input Card
        input_card = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")
        input_card.pack(fill="x", padx=16, pady=(0, 14), ipady=8)

        ctk.CTkLabel(
            input_card,
            text="Enter YouTube Video or Shorts Link",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", padx=16, pady=(10, 2))

        ctk.CTkLabel(
            input_card,
            text="Paste any YouTube URL to extract all resolutions (8K, 4K, 1080p), 60 FPS streams, and pristine audio",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(0, 10))

        # URL Input Row
        input_row = ctk.CTkFrame(input_card, fg_color="transparent")
        input_row.pack(fill="x", padx=16, pady=(0, 8))

        self.url_entry = ctk.CTkEntry(
            input_row,
            placeholder_text="Paste YouTube link (e.g. https://www.youtube.com/watch?v=...)",
            height=42,
            font=ctk.CTkFont(size=13),
            fg_color="#030712",
            border_color="#374151"
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.url_entry.bind("<Return>", lambda e: self.fetch_video_info())

        paste_btn = ctk.CTkButton(
            input_row,
            text="📋 Paste",
            width=80,
            height=42,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#1f2937",
            hover_color="#374151",
            command=self.paste_from_clipboard
        )
        paste_btn.pack(side="left", padx=(0, 8))

        self.fetch_btn = ctk.CTkButton(
            input_row,
            text="🔍 Fetch Qualities",
            width=150,
            height=42,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=self.fetch_video_info
        )
        self.fetch_btn.pack(side="left")

        # Quick Samples Row
        sample_row = ctk.CTkFrame(input_card, fg_color="transparent")
        sample_row.pack(fill="x", padx=16, pady=(0, 4))

        ctk.CTkLabel(
            sample_row,
            text="Quick Samples:",
            font=ctk.CTkFont(size=11),
            text_color="#64748b"
        ).pack(side="left", padx=(0, 8))

        s1_btn = ctk.CTkButton(
            sample_row,
            text="Rick Astley (4K 60FPS)",
            width=150,
            height=24,
            font=ctk.CTkFont(size=10),
            fg_color="#1f2937",
            hover_color="#374151",
            command=lambda: self._load_sample("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        )
        s1_btn.pack(side="left", padx=(0, 6))

        s2_btn = ctk.CTkButton(
            sample_row,
            text="Me at the zoo (Short)",
            width=140,
            height=24,
            font=ctk.CTkFont(size=10),
            fg_color="#1f2937",
            hover_color="#374151",
            command=lambda: self._load_sample("https://www.youtube.com/watch?v=jNQXAC9IVRw")
        )
        s2_btn.pack(side="left")

        self.status_lbl = ctk.CTkLabel(
            input_card,
            text="Ready. Paste a link or click a sample to fetch all available formats.",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        self.status_lbl.pack(anchor="w", padx=16, pady=(4, 2))

        # Video Details Section (Populated dynamically)
        self.video_details_frame = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")

        self.video_header_frame = ctk.CTkFrame(self.video_details_frame, fg_color="transparent")
        self.video_header_frame.pack(fill="x", padx=16, pady=16)

        self.thumb_lbl = ctk.CTkLabel(self.video_header_frame, text="", width=200, height=112, fg_color="#030712", corner_radius=8)
        self.thumb_lbl.pack(side="left", padx=(0, 16))

        self.meta_frame = ctk.CTkFrame(self.video_header_frame, fg_color="transparent")
        self.meta_frame.pack(side="left", fill="both", expand=True)

        self.video_title_lbl = ctk.CTkLabel(
            self.meta_frame,
            text="Video Title",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#ffffff",
            wraplength=580,
            justify="left"
        )
        self.video_title_lbl.pack(anchor="w", pady=(0, 4))

        self.video_sub_lbl = ctk.CTkLabel(
            self.meta_frame,
            text="Channel • Views • Duration",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        self.video_sub_lbl.pack(anchor="w", pady=(0, 10))

        self.quick_dl_btn = ctk.CTkButton(
            self.meta_frame,
            text="⚡ Download Highest Quality (Best MP4)",
            height=34,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c"
        )
        self.quick_dl_btn.pack(anchor="w")

        # Tabs for Formats
        self.tab_view = ctk.CTkTabview(self.video_details_frame, fg_color="#0b0f19")
        self.tab_view.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        self.tab_video = self.tab_view.add("🎬 Video (All Resolutions & 60 FPS)")
        self.tab_audio = self.tab_view.add("🎵 Audio Only (MP3 320k / M4A)")

        self.video_rows_frame = ctk.CTkFrame(self.tab_video, fg_color="transparent")
        self.video_rows_frame.pack(fill="both", expand=True, padx=4, pady=4)

        self.audio_rows_frame = ctk.CTkFrame(self.tab_audio, fg_color="transparent")
        self.audio_rows_frame.pack(fill="both", expand=True, padx=4, pady=4)

        return container

    # ==========================================
    # TAB 2: PLAYLIST DOWNLOADER
    # ==========================================
    def _build_playlist_downloader_frame(self):
        container = ctk.CTkScrollableFrame(self.content_area, fg_color="transparent")

        # 1. URL Input Card
        input_card = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")
        input_card.pack(fill="x", padx=16, pady=16, ipady=4)

        ctk.CTkLabel(
            input_card,
            text="📑  YouTube Playlist Downloader",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", padx=16, pady=(10, 2))

        ctk.CTkLabel(
            input_card,
            text="Download entire YouTube playlists or selectively pick specific videos in MP4 video or MP3 audio:",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(0, 10))

        # Input row
        in_row = ctk.CTkFrame(input_card, fg_color="transparent")
        in_row.pack(fill="x", padx=16, pady=(0, 6))

        self.playlist_url_entry = ctk.CTkEntry(
            in_row,
            placeholder_text="Paste YouTube Playlist URL (e.g. https://www.youtube.com/playlist?list=...)",
            height=40,
            font=ctk.CTkFont(size=12),
            fg_color="#030712",
            border_color="#374151"
        )
        self.playlist_url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.playlist_url_entry.bind("<Return>", lambda event: self.fetch_playlist_info())

        paste_btn = ctk.CTkButton(
            in_row,
            text="📋 Paste",
            width=75,
            height=40,
            font=ctk.CTkFont(size=12),
            fg_color="#1f2937",
            hover_color="#374151",
            command=self._paste_playlist_url
        )
        paste_btn.pack(side="left", padx=(0, 8))

        self.fetch_playlist_btn = ctk.CTkButton(
            in_row,
            text="🔍 Fetch Playlist",
            width=140,
            height=40,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#ef4444",
            hover_color="#dc2626",
            command=self.fetch_playlist_info
        )
        self.fetch_playlist_btn.pack(side="left")

        self.playlist_status_lbl = ctk.CTkLabel(
            input_card,
            text="Enter a playlist URL and click 'Fetch Playlist' to load all videos.",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        self.playlist_status_lbl.pack(anchor="w", padx=16, pady=(2, 8))

        # 2. Playlist Package Card (Initially Hidden)
        self.playlist_package_card = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")
        # Hidden initially; packed dynamically after fetch

        # Package Header
        pkg_top = ctk.CTkFrame(self.playlist_package_card, fg_color="transparent")
        pkg_top.pack(fill="x", padx=16, pady=(12, 6))

        self.playlist_title_lbl = ctk.CTkLabel(
            pkg_top,
            text="Playlist Title",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#ffffff",
            anchor="w"
        )
        self.playlist_title_lbl.pack(anchor="w")

        self.playlist_meta_lbl = ctk.CTkLabel(
            pkg_top,
            text="Channel • Total Videos • Selected: 0",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w"
        )
        self.playlist_meta_lbl.pack(anchor="w", pady=(2, 6))

        # Controls Bar (Format, Quality, Select All, Download Selected)
        ctrl_bar = ctk.CTkFrame(self.playlist_package_card, fg_color="#030712", corner_radius=8, height=48)
        ctrl_bar.pack(fill="x", padx=16, pady=(0, 10))

        # Select All / Deselect All
        self.select_all_btn = ctk.CTkButton(
            ctrl_bar,
            text="Deselect All",
            width=95,
            height=30,
            font=ctk.CTkFont(size=11),
            fg_color="#1f2937",
            hover_color="#374151",
            command=self._toggle_select_all_playlist
        )
        self.select_all_btn.pack(side="left", padx=(10, 8), pady=8)

        # Mode Selector (Video MP4 vs Audio MP3 vs Audio M4A)
        ctk.CTkLabel(ctrl_bar, text="Format:", font=ctk.CTkFont(size=11), text_color="#cbd5e1").pack(side="left", padx=(4, 4))
        self.playlist_format_menu = ctk.CTkOptionMenu(
            ctrl_bar,
            values=["🎬 MP4 Video", "🎵 MP3 (320k)", "🎵 M4A Audio"],
            width=130,
            height=30,
            font=ctk.CTkFont(size=11),
            fg_color="#1f2937",
            button_color="#374151",
            command=self._on_playlist_format_changed
        )
        self.playlist_format_menu.pack(side="left", padx=(0, 10))

        # Quality Selector (for video)
        self.playlist_quality_lbl = ctk.CTkLabel(ctrl_bar, text="Quality:", font=ctk.CTkFont(size=11), text_color="#cbd5e1")
        self.playlist_quality_lbl.pack(side="left", padx=(0, 4))
        self.playlist_quality_menu = ctk.CTkOptionMenu(
            ctrl_bar,
            values=["Best Available", "1080p Full HD", "720p HD", "480p", "360p"],
            width=120,
            height=30,
            font=ctk.CTkFont(size=11),
            fg_color="#1f2937",
            button_color="#374151"
        )
        self.playlist_quality_menu.pack(side="left", padx=(0, 10))

        # Create subfolder checkbox
        self.playlist_subfolder_cb = ctk.CTkCheckBox(
            ctrl_bar,
            text="Save in Subfolder",
            font=ctk.CTkFont(size=11),
            fg_color="#ef4444",
            text_color="#e2e8f0"
        )
        self.playlist_subfolder_cb.select()
        self.playlist_subfolder_cb.pack(side="left", padx=(0, 10))

        # Download Selected Button
        self.playlist_dl_btn = ctk.CTkButton(
            ctrl_bar,
            text="⬇ Download Selected",
            width=175,
            height=32,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            command=self.start_playlist_download
        )
        self.playlist_dl_btn.pack(side="right", padx=(0, 10))

        # Stop Button
        self.playlist_stop_btn = ctk.CTkButton(
            ctrl_bar,
            text="■ Stop Batch",
            width=100,
            height=32,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#991b1b",
            hover_color="#7f1d1d",
            command=self.stop_playlist_batch
        )
        # Hidden by default

        # Videos List Container
        self.playlist_items_frame = ctk.CTkFrame(self.playlist_package_card, fg_color="transparent")
        self.playlist_items_frame.pack(fill="both", expand=True, padx=16, pady=(0, 14))

        return container

    # ==========================================
    # TAB 3: UNIVERSAL VIDEO DOWNLOADER
    # ==========================================
    def _build_universal_downloader_frame(self):
        container = ctk.CTkScrollableFrame(self.content_area, fg_color="transparent")

        # ---- Hero Header ----
        hero = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")
        hero.pack(fill="x", padx=16, pady=16, ipady=4)

        ctk.CTkLabel(
            hero,
            text="🌐  Universal Video Downloader",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", padx=16, pady=(10, 2))

        ctk.CTkLabel(
            hero,
            text="Extract and download video resources from 1,750+ supported sites OR any website with embedded players/streams, with full quality selection.",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(0, 10))

        # Supported sites pill strip
        sites_row = ctk.CTkFrame(hero, fg_color="transparent")
        sites_row.pack(anchor="w", padx=16, pady=(0, 10))
        for site in ["Twitter/X", "TikTok", "Instagram", "Reddit", "Vimeo", "Twitch", "Facebook", "Dailymotion", "HLS / MP4", "Any Embedded Video"]:
            ctk.CTkLabel(
                sites_row,
                text=site,
                font=ctk.CTkFont(size=10, weight="bold"),
                text_color="#94a3b8",
                fg_color="#1e293b",
                corner_radius=6,
                padx=8, pady=3
            ).pack(side="left", padx=3)

        # ---- URL Input Row ----
        in_row = ctk.CTkFrame(hero, fg_color="transparent")
        in_row.pack(fill="x", padx=16, pady=(4, 6))

        self.universal_url_entry = ctk.CTkEntry(
            in_row,
            placeholder_text="Paste any website or video URL (Twitter, TikTok, Instagram, Vimeo, blogs, embedded players, .m3u8, .mp4...)",
            height=42,
            font=ctk.CTkFont(size=12),
            fg_color="#030712",
            border_color="#374151"
        )
        self.universal_url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.universal_url_entry.bind("<Return>", lambda e: self.universal_fetch_info())

        paste_btn = ctk.CTkButton(
            in_row, text="📋 Paste", width=75, height=42,
            font=ctk.CTkFont(size=12), fg_color="#1f2937", hover_color="#374151",
            command=self._universal_paste_url
        )
        paste_btn.pack(side="left", padx=(0, 8))

        self.universal_fetch_btn = ctk.CTkButton(
            in_row, text="🔍 Analyze", width=130, height=42,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#7c3aed", hover_color="#6d28d9",
            command=self.universal_fetch_info
        )
        self.universal_fetch_btn.pack(side="left")

        self.universal_status_lbl = ctk.CTkLabel(
            hero, text="Enter any website or video URL above and click Analyze.",
            font=ctk.CTkFont(size=11), text_color="#94a3b8"
        )
        self.universal_status_lbl.pack(anchor="w", padx=16, pady=(2, 10))

        # ---- Result Card (hidden until fetch) ----
        self.universal_result_card = ctk.CTkFrame(
            container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937"
        )

        # ---- Multi-Resource Selector Bar (shown only if >1 video found on webpage) ----
        self.universal_resource_bar = ctk.CTkFrame(
            self.universal_result_card, fg_color="#1e1b4b", corner_radius=8
        )
        self.universal_resource_lbl = ctk.CTkLabel(
            self.universal_resource_bar,
            text="🎞️ Multiple videos found on this page:",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#c4b5fd"
        )
        self.universal_resource_lbl.pack(side="left", padx=(12, 8), pady=8)

        self.universal_resource_menu = ctk.CTkOptionMenu(
            self.universal_resource_bar,
            values=["Video #1"],
            width=360, height=30,
            font=ctk.CTkFont(size=11),
            fg_color="#0f172a", button_color="#4c1d95",
            command=self._on_universal_resource_selected
        )
        self.universal_resource_menu.pack(side="left", fill="x", expand=True, padx=(0, 12), pady=6)

        # ---- Metadata Header Row (Thumbnail + Info) ----
        meta_row = ctk.CTkFrame(self.universal_result_card, fg_color="transparent")
        meta_row.pack(fill="x", padx=16, pady=(14, 6))

        self.universal_thumb_lbl = ctk.CTkLabel(
            meta_row, text="🌐", width=200, height=112,
            fg_color="#030712", corner_radius=8,
            font=ctk.CTkFont(size=24)
        )
        self.universal_thumb_lbl.pack(side="left", padx=(0, 14))

        left_meta = ctk.CTkFrame(meta_row, fg_color="transparent")
        left_meta.pack(side="left", fill="both", expand=True)

        badge_row = ctk.CTkFrame(left_meta, fg_color="transparent")
        badge_row.pack(fill="x")

        self.universal_site_badge = ctk.CTkLabel(
            badge_row, text="Site", font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#a78bfa", fg_color="#1e1b4b", corner_radius=6, padx=8, pady=3
        )
        self.universal_site_badge.pack(side="left")

        self.universal_browser_btn = ctk.CTkButton(
            badge_row, text="🌐 Open Source Page", width=130, height=26,
            font=ctk.CTkFont(size=11), fg_color="#1e293b", hover_color="#334155",
            command=lambda: webbrowser.open(self.universal_video_data.get('webpage_url', '')) if self.universal_video_data else None
        )
        self.universal_browser_btn.pack(side="right")

        self.universal_title_lbl = ctk.CTkLabel(
            left_meta, text="Video Title",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#f1f5f9", anchor="w", justify="left", wraplength=540
        )
        self.universal_title_lbl.pack(anchor="w", pady=(6, 2))

        self.universal_meta_lbl = ctk.CTkLabel(
            left_meta, text="Uploader • Duration • Views",
            font=ctk.CTkFont(size=11), text_color="#94a3b8", anchor="w"
        )
        self.universal_meta_lbl.pack(anchor="w", pady=(0, 8))

        # ---- Dynamic Quality Picker & Quick Download Bar ----
        simple_row = ctk.CTkFrame(left_meta, fg_color="#030712", corner_radius=8)
        simple_row.pack(fill="x", pady=(2, 0))

        ctk.CTkLabel(
            simple_row, text="Quality:", font=ctk.CTkFont(size=11, weight="bold"), text_color="#cbd5e1"
        ).pack(side="left", padx=(10, 6), pady=8)

        self.universal_fmt_menu = ctk.CTkOptionMenu(
            simple_row,
            values=["🎬 Best Video (MP4)", "🎵 Audio Only — MP3 (320k)", "🎵 Audio Only — M4A", "📦 Best Available (Original)"],
            width=280, height=32, font=ctk.CTkFont(size=11),
            fg_color="#1f2937", button_color="#374151",
            command=self._on_universal_quick_fmt_changed
        )
        self.universal_fmt_menu.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=6)

        self.universal_dl_btn = ctk.CTkButton(
            simple_row, text="⬇ Download", width=130, height=32,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#7c3aed", hover_color="#6d28d9",
            command=self.universal_start_download
        )
        self.universal_dl_btn.pack(side="right", padx=(0, 8), pady=6)

        # ---- All Qualities & Audio Streams Tabs (always visible for easy choosing) ----
        self.universal_tab_view = ctk.CTkTabview(self.universal_result_card, fg_color="#0b0f19")
        self.universal_tab_view.pack(fill="both", expand=True, padx=16, pady=(6, 16))

        self.universal_tab_video = self.universal_tab_view.add("🎬 All Video Qualities")
        self.universal_tab_audio = self.universal_tab_view.add("🎵 Audio Only (MP3 / M4A)")

        self.universal_video_formats_frame = ctk.CTkFrame(self.universal_tab_video, fg_color="transparent")
        self.universal_video_formats_frame.pack(fill="both", expand=True, padx=4, pady=4)

        self.universal_audio_formats_frame = ctk.CTkFrame(self.universal_tab_audio, fg_color="transparent")
        self.universal_audio_formats_frame.pack(fill="both", expand=True, padx=4, pady=4)

        return container

    # ==========================================
    # LOGIC: UNIVERSAL DOWNLOADER
    # ==========================================
    def _universal_paste_url(self):
        try:
            clip = self.clipboard_get().strip()
            if clip:
                self.universal_url_entry.delete(0, "end")
                self.universal_url_entry.insert(0, clip)
                self.universal_fetch_info()
        except Exception:
            pass

    def universal_fetch_info(self):
        url = self.universal_url_entry.get().strip()
        if not url:
            self.universal_status_lbl.configure(text="Please paste a video or website URL first.", text_color="#f87171")
            return

        if not re.match(r'^https?://', url, re.IGNORECASE):
            url = 'https://' + url
            self.universal_url_entry.delete(0, "end")
            self.universal_url_entry.insert(0, url)

        # Redirect YouTube to Single Downloader tab
        if "youtube.com/watch" in url or "youtu.be/" in url:
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, url)
            self.select_tab("single")
            self.fetch_video_info()
            return

        # Redirect YouTube playlists to Playlist tab
        if "youtube.com/playlist" in url or ("youtube.com" in url and "list=" in url):
            self.playlist_url_entry.delete(0, "end")
            self.playlist_url_entry.insert(0, url)
            self.select_tab("playlist")
            self.fetch_playlist_info()
            return

        self.universal_fetch_btn.configure(state="disabled", text="Analyzing...")
        self.universal_status_lbl.configure(text="Scanning page, embedded players & video qualities...", text_color="#38bdf8")
        auth_config = self._get_auth_config()

        def worker():
            try:
                data = ytdlp_service.extract_universal_video_info(url, auth_config)
                self.after(0, lambda: self._on_universal_fetched(data, reset_resources=True))
            except Exception as e:
                err = str(e)
                self.after(0, lambda: self._on_universal_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_universal_fetched(self, data, reset_resources=True):
        self.universal_fetch_btn.configure(state="normal", text="🔍 Analyze")
        self.universal_video_data = data
        self.universal_dl_btn.configure(state="normal", text="⬇ Download", fg_color="#7c3aed")

        if reset_resources:
            self.universal_resources = data.get('resources') or []
            if len(self.universal_resources) > 1:
                self.universal_resource_map = {}
                r_labels = []
                for r in self.universal_resources:
                    idx = r.get('index', len(r_labels) + 1)
                    r_title = (r.get('title') or f'Video #{idx}')[:48]
                    r_dur = r.get('duration_str', '')
                    r_lbl = f"#{idx}: {r_title}" + (f" ({r_dur})" if r_dur and r_dur != '00:00' else "")
                    # Ensure unique dropdown labels
                    while r_lbl in self.universal_resource_map:
                        r_lbl += " "
                    self.universal_resource_map[r_lbl] = r
                    r_labels.append(r_lbl)
                self.universal_resource_lbl.configure(text=f"🎞️ {len(self.universal_resources)} Video Resources Found:")
                self.universal_resource_menu.configure(values=r_labels)
                self.universal_resource_menu.set(r_labels[0])
                if not self.universal_resource_bar.winfo_ismapped():
                    self.universal_resource_bar.pack(fill="x", padx=16, pady=(12, 0), before=self.universal_thumb_lbl.master)
            else:
                self.universal_resource_bar.pack_forget()

        title     = data.get('title', 'Unknown')
        uploader  = data.get('uploader', '')
        duration  = data.get('duration_str', '')
        views     = data.get('view_count', '')
        extractor = data.get('extractor', 'Unknown Site')

        meta_parts = []
        if uploader: meta_parts.append(uploader)
        if duration and duration != '00:00': meta_parts.append(f"🕐 {duration}")
        if views and views != 'N/A': meta_parts.append(f"👁 {views} views")

        v_count = len(data.get('video_formats', []))
        a_count = len(data.get('audio_formats', []))
        resolved_via = data.get('resolved_via')
        res_note = f" ({len(self.universal_resources)} videos found)" if len(self.universal_resources) > 1 else ""
        if resolved_via:
            status_txt = f"✓ Video stream captured from {extractor}{res_note} — {v_count} quality option(s), {a_count} audio stream(s)."
        else:
            status_txt = f"✓ Video ready from {extractor}{res_note} — {v_count} quality option(s), {a_count} audio stream(s)."

        self.universal_status_lbl.configure(text=status_txt, text_color="#34d399")
        self.universal_site_badge.configure(text=f"  {extractor}  ")
        self.universal_title_lbl.configure(text=title[:110])
        self.universal_meta_lbl.configure(text="   •   ".join(meta_parts) if meta_parts else extractor)

        # Load thumbnail preview asynchronously
        self.universal_thumb_lbl.configure(image=None, text="🌐")
        thumb_url = data.get('thumbnail')
        if thumb_url:
            threading.Thread(
                target=self._load_universal_thumbnail,
                args=(thumb_url, data.get('http_headers')),
                daemon=True
            ).start()

        # Populate Quick Download quality selector + full format rows
        self._populate_universal_quality_menu(data)
        self._render_universal_formats(data)

        if not self.universal_result_card.winfo_ismapped():
            self.universal_result_card.pack(fill="x", padx=16, pady=(0, 16))

    def _on_universal_resource_selected(self, selected_label):
        res_item = self.universal_resource_map.get(selected_label)
        if not res_item:
            return
        cached = res_item.get('data')
        if cached:
            self._on_universal_fetched(cached, reset_resources=False)
            return

        # Lazy extract resource details if it was a multi-video URL entry
        target_url = res_item.get('url')
        if not target_url:
            return
        self.universal_status_lbl.configure(text=f"Loading qualities for {selected_label}...", text_color="#38bdf8")
        auth_config = self._get_auth_config()

        def worker():
            try:
                loaded = ytdlp_service.extract_universal_video_info(target_url, auth_config)
                res_item['data'] = loaded
                self.after(0, lambda: self._on_universal_fetched(loaded, reset_resources=False))
            except Exception as e:
                err = str(e)
                self.after(0, lambda: self._on_universal_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _load_universal_thumbnail(self, thumb_url, http_headers=None):
        try:
            hdrs = dict(http_headers) if http_headers else {'User-Agent': 'Mozilla/5.0'}
            req = urllib.request.Request(thumb_url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=5) as resp:
                img_bytes = resp.read()
            pil_img = Image.open(io.BytesIO(img_bytes))
            pil_img.thumbnail((200, 112))
            ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=pil_img.size)
            self.after(0, lambda img=ctk_img: self.universal_thumb_lbl.configure(image=img, text=""))
        except Exception:
            pass

    def _populate_universal_quality_menu(self, data):
        self.universal_quick_map = {}
        options = []

        for fmt in data.get('video_formats', []):
            size_part = f" • ~{fmt['size_str']}" if fmt.get('size_str') and fmt['size_str'] != 'Unknown' else ""
            codec_part = f" • {fmt['codec']}" if fmt.get('codec') and fmt['codec'] != 'MP4/Auto' else ""
            disp = f"🎬 {fmt['label']}{size_part}{codec_part}"
            while disp in self.universal_quick_map:
                disp += " "
            self.universal_quick_map[disp] = (
                fmt['format_id'], 'video', 'mp4', fmt['label'], fmt.get('direct_url', '')
            )
            options.append(disp)

        if not options:
            disp_best = "🎬 Best Available Video (MP4)"
            self.universal_quick_map[disp_best] = ('bestvideo+bestaudio/best', 'video', 'mp4', 'Best Video MP4', '')
            options.append(disp_best)

        # Standard universal audio & original container options
        presets = [
            ("🎵 Audio Only — MP3 (320k)", ('bestaudio/best', 'audio', 'mp3', 'Best Audio MP3', '')),
            ("🎵 Audio Only — M4A (AAC)", ('bestaudio/best', 'audio', 'm4a', 'Best Audio M4A', '')),
            ("📦 Best Available (Original Container)", ('bestvideo+bestaudio/best', 'original', 'mp4', 'Best Original', '')),
        ]
        for disp, spec in presets:
            self.universal_quick_map[disp] = spec
            options.append(disp)

        self.universal_fmt_menu.configure(values=options)
        self.universal_fmt_menu.set(options[0])

    def _on_universal_quick_fmt_changed(self, choice):
        self.universal_dl_btn.configure(state="normal", text="⬇ Download", fg_color="#7c3aed")

    def _on_universal_error(self, err):
        self.universal_fetch_btn.configure(state="normal", text="🔍 Analyze")
        short_err = err[:140] if len(err) > 140 else err
        self.universal_status_lbl.configure(
            text=f"Failed to analyze: {short_err}",
            text_color="#f87171"
        )

    def _render_universal_formats(self, data):
        for w in self.universal_video_formats_frame.winfo_children():
            w.destroy()
        for w in self.universal_audio_formats_frame.winfo_children():
            w.destroy()

        video_fmts = data.get('video_formats', [])
        audio_fmts = data.get('audio_formats', [])

        if not video_fmts:
            ctk.CTkLabel(
                self.universal_video_formats_frame,
                text="No separate video resolutions reported (use Quick Download above for Best Available).",
                font=ctk.CTkFont(size=11), text_color="#64748b"
            ).pack(anchor="w", pady=10)
        else:
            for idx, fmt in enumerate(video_fmts):
                row = ctk.CTkFrame(self.universal_video_formats_frame, fg_color="#030712", corner_radius=8, height=48)
                row.pack(fill="x", pady=3)
                row.pack_propagate(False)

                h = fmt.get('height', 0)
                badge_bg = "#451a03" if h >= 2160 else ("#312e81" if h >= 1440 else ("#1e3a8a" if h >= 1080 else ("#064e3b" if h >= 720 else "#1e293b")))
                badge_txt = "#fbbf24" if h >= 2160 else ("#a5b4fc" if h >= 1440 else ("#93c5fd" if h >= 1080 else ("#6ee7b7" if h >= 720 else "#cbd5e1")))
                badge_text = f" {h}p " if h >= 90 else " AUTO "

                ctk.CTkLabel(
                    row, text=badge_text,
                    font=ctk.CTkFont(size=12, weight="bold"),
                    fg_color=badge_bg, text_color=badge_txt,
                    corner_radius=6, width=66
                ).pack(side="left", padx=(10, 8), pady=8)

                fps = fmt.get('fps', 0)
                if fps >= 50:
                    ctk.CTkLabel(
                        row, text=f" {fps} FPS ",
                        font=ctk.CTkFont(size=11, weight="bold"),
                        fg_color="#064e3b", text_color="#34d399", corner_radius=4
                    ).pack(side="left", padx=(0, 8))

                audio_badge = "🔊 Audio Included" if fmt.get('has_audio') else "🔊 Audio Merged"
                codec_str = fmt.get('codec') or 'Auto'
                size_str = fmt.get('size_str') or 'Unknown'
                info_txt = f"{fmt['label']}   •   Codec: {codec_str}   •   Size: {size_str}   •   {audio_badge}"
                ctk.CTkLabel(
                    row, text=info_txt,
                    font=ctk.CTkFont(size=11), text_color="#e2e8f0"
                ).pack(side="left")

                dl_btn = ctk.CTkButton(
                    row, text="⬇ Download MP4", width=130, height=30,
                    font=ctk.CTkFont(size=11, weight="bold"),
                    fg_color="#1f2937", hover_color="#7c3aed"
                )
                dl_btn.pack(side="right", padx=10, pady=8)

                def make_vid_dl(f=fmt, b=dl_btn, row_i=idx):
                    return lambda: self._universal_download_specific(
                        f['format_id'], 'video', 'mp4', f['label'],
                        btn=b, direct_url=f.get('direct_url', ''), row_idx=row_i
                    )
                dl_btn.configure(command=make_vid_dl())

        # Always show MP3/M4A universal extraction + detected raw audio streams
        presets = [
            ("MP3 Audio (High Quality 320kbps)", "mp3", "bestaudio/best", "Extracted using FFmpeg (compatible with all devices)"),
            ("M4A Audio (AAC High Quality)", "m4a", "bestaudio/best", "Crisp AAC audio stream")
        ]
        for title, ext, fid, note in presets:
            row = ctk.CTkFrame(self.universal_audio_formats_frame, fg_color="#030712", corner_radius=8, height=50)
            row.pack(fill="x", pady=3)
            row.pack_propagate(False)

            ctk.CTkLabel(
                row, text=f" 🎵 {ext.upper()} ",
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#064e3b", text_color="#34d399", corner_radius=6, width=70
            ).pack(side="left", padx=(10, 8), pady=8)

            ctk.CTkLabel(
                row, text=f"{title}   •   {note}",
                font=ctk.CTkFont(size=11), text_color="#e2e8f0"
            ).pack(side="left")

            a_btn = ctk.CTkButton(
                row, text=f"⬇ Download .{ext.upper()}", width=135, height=30,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1f2937", hover_color="#059669"
            )
            a_btn.pack(side="right", padx=10, pady=8)

            def make_preset_a(f=fid, e=ext, t=title, b=a_btn):
                return lambda: self._universal_download_specific(f, 'audio', e, t, btn=b)
            a_btn.configure(command=make_preset_a())

        for idx, fmt in enumerate(audio_fmts):
            row = ctk.CTkFrame(self.universal_audio_formats_frame, fg_color="#0f172a", corner_radius=8, height=46)
            row.pack(fill="x", pady=3)
            row.pack_propagate(False)

            ext_upper = (fmt.get('ext') or 'audio').upper()
            ctk.CTkLabel(
                row, text=f" {ext_upper} ",
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1e293b", text_color="#34d399", corner_radius=6, width=70
            ).pack(side="left", padx=(10, 8), pady=8)

            abr = fmt.get('abr', 0)
            abr_str = f"{int(abr)} kbps" if abr else "Auto bitrate"
            ctk.CTkLabel(
                row, text=f"Stream ({abr_str})   •   Codec: {fmt.get('codec', '')}   •   Size: {fmt.get('size', 'Unknown')}",
                font=ctk.CTkFont(size=11), text_color="#94a3b8"
            ).pack(side="left")

            orig_btn = ctk.CTkButton(
                row, text=f"⬇ .{ext_upper}", width=100, height=28,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1f2937", hover_color="#059669"
            )
            orig_btn.pack(side="right", padx=10, pady=8)

            def make_orig(f=fmt, b=orig_btn, row_i=idx):
                return lambda: self._universal_download_specific(
                    f['format_id'], 'audio', f.get('ext', 'mp3'), f"{ext_upper} {abr_str}",
                    btn=b, direct_url=f.get('direct_url', ''), row_idx=row_i
                )
            orig_btn.configure(command=make_orig())

    def universal_start_download(self):
        if not self.universal_video_data:
            return
        fmt_choice = self.universal_fmt_menu.get()
        spec = self.universal_quick_map.get(fmt_choice)
        if spec:
            format_id, dl_type, ext, lbl, direct_url = spec
        else:
            dl_type, format_id, ext, lbl, direct_url = 'video', 'bestvideo+bestaudio/best', 'mp4', 'Best Video MP4', ''

        self._universal_download_specific(format_id, dl_type, ext, lbl, btn=self.universal_dl_btn, direct_url=direct_url)

    def _universal_download_specific(self, format_id, dl_type, ext, label, btn=None, direct_url='', row_idx=0):
        if not self.universal_video_data:
            return
        url = direct_url or self.universal_video_data.get('download_url') or self.universal_video_data.get('webpage_url') or self.universal_url_entry.get().strip()
        title = self.universal_video_data.get('title', 'Video')
        http_headers = self.universal_video_data.get('http_headers')
        self.start_download(
            url=url,
            dl_type=dl_type,
            format_id=format_id,
            ext=ext,
            quality_label=label,
            format_key=f"univ_{row_idx}_{format_id}_{ext}",
            btn=btn or self.universal_dl_btn,
            custom_title=title,
            http_headers=http_headers
        )

    # ==========================================
    # TAB 4: SETTINGS & PRIVACY
    # ==========================================
    def _build_settings_frame(self):
        container = ctk.CTkScrollableFrame(self.content_area, fg_color="transparent")

        # 1. Download Destination Card
        folder_card = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")
        folder_card.pack(fill="x", padx=16, pady=(14, 14), ipady=8)

        ctk.CTkLabel(
            folder_card,
            text="📂  Download Destination Directory",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", padx=16, pady=(10, 2))

        ctk.CTkLabel(
            folder_card,
            text="Choose where all downloaded videos, playlists, and audio files are saved:",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(0, 8))

        dest_row = ctk.CTkFrame(folder_card, fg_color="transparent")
        dest_row.pack(fill="x", padx=16, pady=(0, 8))

        self.dest_entry = ctk.CTkEntry(
            dest_row,
            height=36,
            font=ctk.CTkFont(size=12),
            fg_color="#030712",
            border_color="#374151"
        )
        self.dest_entry.insert(0, self.download_destination)
        self.dest_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        browse_dest_btn = ctk.CTkButton(
            dest_row,
            text="Browse...",
            width=100,
            height=36,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#1f2937",
            hover_color="#374151",
            command=self.choose_download_directory
        )
        browse_dest_btn.pack(side="left")

        # 2. Authentication & Cookie Settings Card
        auth_card = ctk.CTkFrame(container, fg_color="#111827", corner_radius=12, border_width=1, border_color="#1f2937")
        auth_card.pack(fill="x", padx=16, pady=(0, 14), ipady=8)

        ctk.CTkLabel(
            auth_card,
            text="🔒  YouTube Authentication & Anti-Bot Bypass",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", padx=16, pady=(10, 2))

        ctk.CTkLabel(
            auth_card,
            text="Configure how age-restricted, private, or bot-blocked videos are handled:",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(0, 10))

        self.auth_mode_var = ctk.StringVar(value="none")

        # Option 1: Safe Mode
        opt1_frame = ctk.CTkFrame(auth_card, fg_color="#030712", corner_radius=8)
        opt1_frame.pack(fill="x", padx=16, pady=4, ipady=4)

        ctk.CTkRadioButton(
            opt1_frame,
            text="Safe Mode (Anonymous, Zero Browser Access)",
            variable=self.auth_mode_var,
            value="none",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#34d399",
            fg_color="#10b981"
        ).pack(anchor="w", padx=12, pady=(6, 2))

        ctk.CTkLabel(
            opt1_frame,
            text="Recommended for privacy. Does not touch or inspect any browser files on your computer.",
            font=ctk.CTkFont(size=11),
            text_color="#64748b"
        ).pack(anchor="w", padx=36, pady=(0, 6))

        # Option 2: Browser Session
        opt2_frame = ctk.CTkFrame(auth_card, fg_color="#030712", corner_radius=8)
        opt2_frame.pack(fill="x", padx=16, pady=4, ipady=4)

        opt2_row = ctk.CTkFrame(opt2_frame, fg_color="transparent")
        opt2_row.pack(fill="x", padx=12, pady=(6, 2))

        ctk.CTkRadioButton(
            opt2_row,
            text="Use Local Browser Session:",
            variable=self.auth_mode_var,
            value="browser",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#e2e8f0",
            fg_color="#ef4444"
        ).pack(side="left", padx=(0, 12))

        self.browser_dropdown = ctk.CTkComboBox(
            opt2_row,
            values=["Opera GX", "Microsoft Edge", "Google Chrome", "Mozilla Firefox"],
            width=160,
            height=30,
            font=ctk.CTkFont(size=11)
        )
        self.browser_dropdown.set("Opera GX")
        self.browser_dropdown.pack(side="left")

        ctk.CTkLabel(
            opt2_frame,
            text="Runs 100% locally on your PC to authenticate age-restricted or anti-bot checked videos.",
            font=ctk.CTkFont(size=11),
            text_color="#64748b"
        ).pack(anchor="w", padx=36, pady=(0, 6))

        # Option 3: Upload cookies.txt
        opt3_frame = ctk.CTkFrame(auth_card, fg_color="#030712", corner_radius=8)
        opt3_frame.pack(fill="x", padx=16, pady=4, ipady=4)

        opt3_row = ctk.CTkFrame(opt3_frame, fg_color="transparent")
        opt3_row.pack(fill="x", padx=12, pady=(6, 2))

        ctk.CTkRadioButton(
            opt3_row,
            text="Load Custom cookies.txt File:",
            variable=self.auth_mode_var,
            value="file",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#e2e8f0",
            fg_color="#ef4444"
        ).pack(side="left", padx=(0, 12))

        self.cookie_browse_btn = ctk.CTkButton(
            opt3_row,
            text="Select File...",
            width=120,
            height=28,
            font=ctk.CTkFont(size=11),
            fg_color="#1f2937",
            hover_color="#374151",
            command=self.select_cookie_file
        )
        self.cookie_browse_btn.pack(side="left")

        self.cookie_path_lbl = ctk.CTkLabel(
            opt3_frame,
            text="No cookie file selected.",
            font=ctk.CTkFont(size=11),
            text_color="#64748b"
        )
        self.cookie_path_lbl.pack(anchor="w", padx=36, pady=(0, 6))

        return container

    # ==========================================
    # LOGIC: SETTINGS & DIRECTORY
    # ==========================================
    def choose_download_directory(self):
        folder = filedialog.askdirectory(title="Choose Downloads Folder", initialdir=self.download_destination)
        if folder:
            self.download_destination = folder
            self.dest_entry.delete(0, "end")
            self.dest_entry.insert(0, folder)
            ytdlp_service.DOWNLOADS_DIR = folder

    def select_cookie_file(self):
        file_path = filedialog.askopenfilename(
            title="Select Exported cookies.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if file_path:
            self.custom_cookie_file = file_path
            self.auth_mode_var.set("file")
            fname = os.path.basename(file_path)
            self.cookie_browse_btn.configure(text="Loaded: " + fname[:10])
            self.cookie_path_lbl.configure(text=f"Selected: {file_path}", text_color="#34d399")

    def _get_auth_config(self):
        mode = self.auth_mode_var.get()
        browser_choice = self.browser_dropdown.get().lower()
        browser_map = {
            "opera gx": "opera_gx",
            "microsoft edge": "edge",
            "google chrome": "chrome",
            "mozilla firefox": "firefox"
        }
        b_key = browser_map.get(browser_choice, "opera_gx")

        auth_config = {'mode': mode, 'browser': b_key}
        if mode == 'file' and self.custom_cookie_file:
            auth_config['file_path'] = self.custom_cookie_file
        return auth_config

    def open_downloads_folder(self):
        try:
            os.startfile(self.download_destination)
        except Exception as e:
            pass

    # ==========================================
    # LOGIC: SINGLE VIDEO DOWNLOADER
    # ==========================================
    def _load_sample(self, url):
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        self.fetch_video_info()

    def paste_from_clipboard(self):
        try:
            text = self.clipboard_get()
            if text:
                self.url_entry.delete(0, "end")
                self.url_entry.insert(0, text.strip())
                self.fetch_video_info()
        except Exception:
            pass

    def fetch_video_info(self):
        url = self.url_entry.get().strip()
        if not url:
            self.status_lbl.configure(text="Please enter or paste a valid YouTube URL.", text_color="#f87171")
            return

        # Auto-detect playlist URL
        if "playlist?list=" in url or ("&list=" in url and not "v=" in url):
            self.status_lbl.configure(text="💡 Detected YouTube Playlist! Switching to Playlist Downloader...", text_color="#38bdf8")
            self.playlist_url_entry.delete(0, "end")
            self.playlist_url_entry.insert(0, url)
            self.select_tab("playlist")
            self.fetch_playlist_info()
            return

        self.fetch_btn.configure(state="disabled", text="Analyzing...")
        self.status_lbl.configure(text="Extracting video formats, 60 FPS options, and audio streams...", text_color="#fbbf24")

        auth_config = self._get_auth_config()

        def worker():
            try:
                data = ytdlp_service.extract_video_info(url, auth_config)
                self.after(0, lambda: self._on_info_fetched(data))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda: self._on_info_error(err_msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_info_error(self, err_msg):
        self.fetch_btn.configure(state="normal", text="🔍 Fetch Qualities")
        if "Sign in to confirm" in err_msg or "bot" in err_msg:
            self.status_lbl.configure(text="YouTube anti-bot check triggered. Switch to 'Browser Session' (e.g. Opera GX) in Settings.", text_color="#f87171")
        else:
            self.status_lbl.configure(text=f"Error: {err_msg[:120]}", text_color="#f87171")

    def _on_info_fetched(self, data):
        self.fetch_btn.configure(state="normal", text="🔍 Fetch Qualities")
        self.status_lbl.configure(text=f"✓ Found {data.get('total_video_options', 0)} video quality and FPS options!", text_color="#34d399")
        self.current_video_data = data

        self.video_details_frame.pack(fill="both", expand=True, padx=16, pady=(0, 20))

        self.video_title_lbl.configure(text=data.get('title', 'Unknown Title'))
        self.video_sub_lbl.configure(
            text=f"Channel: {data.get('channel')}   •   Views: {data.get('view_count')}   •   Duration: {data.get('duration_str')}"
        )

        best_v = data.get('best_video')
        if best_v:
            lbl = f"⚡ Download Highest Quality: {best_v.get('res_label')} ({best_v.get('fps')}fps, {best_v.get('filesize_str')})"
            self.quick_dl_btn.configure(
                text=lbl,
                command=lambda: self.start_download(
                    data.get('url'),
                    'video',
                    best_v.get('format_id'),
                    'mp4',
                    f"{best_v.get('res_label')} {best_v.get('fps')}fps",
                    f"quick_{best_v.get('format_id')}"
                )
            )

        thumb_url = data.get('thumbnail')
        if thumb_url:
            threading.Thread(target=self._load_thumbnail, args=(thumb_url,), daemon=True).start()

        self._render_video_formats(data.get('video_formats', []))
        self._render_audio_formats(data.get('audio_formats', []))

    def _load_thumbnail(self, thumb_url):
        try:
            req = urllib.request.Request(thumb_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = resp.read()
            pil_img = Image.open(io.BytesIO(data))
            pil_img.thumbnail((200, 112))
            ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=pil_img.size)
            self.after(0, lambda: self.thumb_lbl.configure(image=ctk_img, text=""))
        except Exception:
            pass

    def _render_video_formats(self, formats):
        for widget in self.video_rows_frame.winfo_children():
            widget.destroy()

        if not formats:
            ctk.CTkLabel(self.video_rows_frame, text="No video formats available.", text_color="#9ca3af").pack(pady=10)
            return

        for f in formats:
            format_key = f"video_{f.get('format_id')}"
            row = ctk.CTkFrame(self.video_rows_frame, fg_color="#030712", corner_radius=8, height=48)
            row.pack(fill="x", pady=3)
            row.pack_propagate(False)

            # Resolution Badge with color hierarchy
            h = f.get('height', 0)
            badge_bg = "#451a03" if h >= 2160 else ("#312e81" if h >= 1440 else ("#1e3a8a" if h >= 1080 else "#1e293b"))
            badge_txt = "#fbbf24" if h >= 2160 else ("#a5b4fc" if h >= 1440 else ("#93c5fd" if h >= 1080 else "#cbd5e1"))

            res_badge = ctk.CTkLabel(
                row,
                text=f" {f.get('height')}p ",
                font=ctk.CTkFont(size=12, weight="bold"),
                fg_color=badge_bg,
                text_color=badge_txt,
                corner_radius=6,
                width=65
            )
            res_badge.pack(side="left", padx=(10, 8), pady=8)

            # FPS Badge
            fps = f.get('fps', 30)
            fps_color = "#34d399" if fps >= 50 else "#94a3b8"
            fps_bg = "#064e3b" if fps >= 50 else "#111827"
            
            fps_badge = ctk.CTkLabel(
                row,
                text=f" {fps} FPS ",
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color=fps_bg,
                text_color=fps_color,
                corner_radius=4
            )
            fps_badge.pack(side="left", padx=(0, 10))

            hdr_str = " [HDR]" if f.get('dynamic_range') == 'HDR' else ""
            info_str = f"{f.get('res_label')}{hdr_str}   •   Codec: {f.get('codec')}   •   Size: {f.get('filesize_str')}   •   🔊 Audio Merged"
            detail_lbl = ctk.CTkLabel(
                row,
                text=info_str,
                font=ctk.CTkFont(size=11),
                text_color="#e2e8f0"
            )
            detail_lbl.pack(side="left")

            dl_btn = ctk.CTkButton(
                row,
                text="⬇ Download MP4",
                width=130,
                height=30,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1f2937",
                hover_color="#dc2626"
            )
            dl_btn.pack(side="right", padx=10, pady=8)

            def make_cmd(fid=f.get('format_id'), qlbl=f"{f.get('res_label')} {f.get('fps')}fps", fk=format_key, b=dl_btn):
                return lambda: self.start_download(self.current_video_data['url'], 'video', fid, 'mp4', qlbl, fk, b)

            dl_btn.configure(command=make_cmd())

    def _render_audio_formats(self, formats):
        for widget in self.audio_rows_frame.winfo_children():
            widget.destroy()

        presets = [
            ("MP3 Audio (High Quality 320kbps)", "mp3", "bestaudio", "Universally compatible with all phones, computers and car audio systems"),
            ("M4A Audio (Original AAC Quality)", "m4a", "bestaudio[ext=m4a]/bestaudio", "Pristine studio AAC audio directly from YouTube")
        ]

        for title, ext, fid, note in presets:
            row = ctk.CTkFrame(self.audio_rows_frame, fg_color="#030712", corner_radius=8, height=52)
            row.pack(fill="x", pady=4)
            row.pack_propagate(False)

            ctk.CTkLabel(
                row,
                text=f" 🎵 {ext.upper()} ",
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#450a0a",
                text_color="#f87171",
                corner_radius=6,
                width=65
            ).pack(side="left", padx=(10, 8), pady=8)

            ctk.CTkLabel(
                row,
                text=f"{title}   •   {note}",
                font=ctk.CTkFont(size=11),
                text_color="#e2e8f0"
            ).pack(side="left")

            dl_btn = ctk.CTkButton(
                row,
                text=f"⬇ Download .{ext.upper()}",
                width=140,
                height=30,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1f2937",
                hover_color="#dc2626"
            )
            dl_btn.pack(side="right", padx=10, pady=8)

            def make_audio_cmd(fid=fid, ext=ext, title=title):
                return lambda: self.start_download(self.current_video_data['url'], 'audio', fid, ext, title, f"audio_{ext}", dl_btn)

            dl_btn.configure(command=make_audio_cmd())

    # ==========================================
    # LOGIC: PLAYLIST DOWNLOADER
    # ==========================================
    def _paste_playlist_url(self):
        try:
            clipboard = self.clipboard_get().strip()
            if clipboard:
                self.playlist_url_entry.delete(0, "end")
                self.playlist_url_entry.insert(0, clipboard)
                self.fetch_playlist_info()
        except Exception:
            pass

    def fetch_playlist_info(self):
        url = self.playlist_url_entry.get().strip()
        if not url:
            self.playlist_status_lbl.configure(text="Please enter or paste a valid YouTube Playlist URL.", text_color="#f87171")
            return

        self.fetch_playlist_btn.configure(state="disabled", text="Fetching Videos...")
        self.playlist_status_lbl.configure(text="Connecting to YouTube & reading playlist entries (fast mode)...", text_color="#38bdf8")

        auth_config = self._get_auth_config()

        def worker():
            try:
                data = ytdlp_service.extract_playlist_info(url, auth_config)
                self.after(0, lambda: self._on_playlist_fetched(data))
            except Exception as e:
                err_msg = str(e)
                if "Sign in to confirm" in err_msg or "confirm you're not a bot" in err_msg:
                    err_msg = "YouTube anti-bot check triggered. You can enable Login under Settings to capture this playlist."
                self.after(0, lambda: self._on_playlist_error(err_msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_playlist_fetched(self, data):
        self.fetch_playlist_btn.configure(state="normal", text="🔍 Fetch Playlist")
        self.playlist_data = data
        total = data.get('total_count', 0)
        title = data.get('title', 'YouTube Playlist')
        uploader = data.get('uploader', 'Unknown Channel')

        if total == 0:
            self.playlist_status_lbl.configure(text="Playlist fetched but contained no playable videos.", text_color="#f87171")
            return

        self.playlist_status_lbl.configure(
            text=f"✓ Successfully loaded {total} videos from '{title}'",
            text_color="#34d399"
        )
        self.playlist_title_lbl.configure(text=f"📑  {title}")
        self.playlist_meta_lbl.configure(text=f"Channel: {uploader}   •   Total Videos: {total}   •   Selected: {total} / {total}")

        # Pack package card if not packed
        if not self.playlist_package_card.winfo_ismapped():
            self.playlist_package_card.pack(fill="x", padx=16, pady=(0, 16))

        self._render_playlist_videos()

    def _on_playlist_error(self, err_msg):
        self.fetch_playlist_btn.configure(state="normal", text="🔍 Fetch Playlist")
        self.playlist_status_lbl.configure(text=f"Failed to fetch playlist: {err_msg}", text_color="#f87171")

    def _render_playlist_videos(self):
        for child in self.playlist_items_frame.winfo_children():
            child.destroy()

        self.playlist_vars = {}
        if not self.playlist_data or not self.playlist_data.get('videos'):
            return

        for idx, item in enumerate(self.playlist_data['videos']):
            row = ctk.CTkFrame(self.playlist_items_frame, fg_color="#0f172a", corner_radius=8, border_width=1, border_color="#1f2937")
            row.pack(fill="x", pady=4, padx=2)

            # Checkbox
            var = ctk.BooleanVar(value=True)
            self.playlist_vars[idx] = var
            cb = ctk.CTkCheckBox(
                row,
                text="",
                variable=var,
                width=24,
                checkbox_width=20,
                checkbox_height=20,
                fg_color="#ef4444",
                hover_color="#dc2626",
                command=self._update_playlist_selection_counter
            )
            cb.pack(side="left", padx=(10, 6), pady=8)

            # Index Badge
            idx_badge = ctk.CTkLabel(
                row,
                text=f"#{item.get('index', idx+1):02d}",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color="#64748b",
                width=34
            )
            idx_badge.pack(side="left", padx=(0, 6))

            # Details: Title & Meta
            text_frame = ctk.CTkFrame(row, fg_color="transparent")
            text_frame.pack(side="left", fill="x", expand=True, padx=(4, 10), pady=6)

            raw_title = item.get('title', f"Video #{idx+1}")
            display_title = (raw_title[:75] + '...') if len(raw_title) > 75 else raw_title
            title_lbl = ctk.CTkLabel(
                text_frame,
                text=display_title,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#f1f5f9",
                anchor="w"
            )
            title_lbl.pack(anchor="w")

            dur_str = item.get('duration_str', '--:--')
            up_str = item.get('uploader') or self.playlist_data.get('uploader', '')
            meta_str = f"Duration: {dur_str}"
            if up_str:
                meta_str += f"   •   {up_str}"

            meta_lbl = ctk.CTkLabel(
                text_frame,
                text=meta_str,
                font=ctk.CTkFont(size=10),
                text_color="#94a3b8",
                anchor="w"
            )
            meta_lbl.pack(anchor="w", pady=(1, 0))

            # Status Label
            status_lbl = ctk.CTkLabel(
                row,
                text="Ready",
                font=ctk.CTkFont(size=11),
                text_color="#94a3b8",
                width=110,
                anchor="e"
            )
            status_lbl.pack(side="left", padx=8)
            item['status_lbl'] = status_lbl

            # Preview Button
            v_url = item.get('url', '')
            play_btn = ctk.CTkButton(
                row,
                text="▶ Play",
                width=65,
                height=28,
                font=ctk.CTkFont(size=11),
                fg_color="#1e293b",
                hover_color="#334155",
                command=lambda u=v_url: webbrowser.open(u) if u else None
            )
            play_btn.pack(side="right", padx=(4, 10), pady=6)

            # Single Video Download Button
            dl_btn = ctk.CTkButton(
                row,
                text="⬇ Download",
                width=95,
                height=28,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1f2937",
                hover_color="#dc2626",
                command=lambda item_idx=idx: self.start_single_playlist_video_download(item_idx)
            )
            dl_btn.pack(side="right", padx=(4, 4), pady=6)
            item['dl_btn'] = dl_btn

        self._update_playlist_selection_counter()

    def _toggle_select_all_playlist(self):
        if not self.playlist_vars:
            return
        all_selected = all(v.get() for v in self.playlist_vars.values())
        new_val = not all_selected
        for v in self.playlist_vars.values():
            v.set(new_val)
        self._update_playlist_selection_counter()

    def _update_playlist_selection_counter(self):
        if not self.playlist_vars or not self.playlist_data:
            return
        selected_count = sum(1 for v in self.playlist_vars.values() if v.get())
        total = len(self.playlist_vars)
        uploader = self.playlist_data.get('uploader', 'Unknown Channel')

        self.playlist_meta_lbl.configure(
            text=f"Channel: {uploader}   •   Total Videos: {total}   •   Selected: {selected_count} / {total}"
        )

        if selected_count == total:
            self.select_all_btn.configure(text="Deselect All")
        else:
            self.select_all_btn.configure(text="Select All")

        self.playlist_dl_btn.configure(text=f"⬇ Download Selected ({selected_count})")
        if selected_count == 0:
            self.playlist_dl_btn.configure(state="disabled")
        else:
            self.playlist_dl_btn.configure(state="normal")

    def _on_playlist_format_changed(self, choice):
        if "MP3" in choice or "Audio" in choice:
            self.playlist_quality_lbl.pack_forget()
            self.playlist_quality_menu.pack_forget()
        else:
            # Re-pack before subfolder checkbox
            self.playlist_quality_lbl.pack(side="left", padx=(0, 4), before=self.playlist_subfolder_cb)
            self.playlist_quality_menu.pack(side="left", padx=(0, 10), before=self.playlist_subfolder_cb)

    def _get_playlist_download_folder(self):
        if self.playlist_subfolder_cb.get() and self.playlist_data:
            raw_title = self.playlist_data.get('title', 'YouTube Playlist')
            # Clean folder name for Windows
            clean_title = re.sub(r'[\\/*?:"<>|]', "", raw_title).strip()
            if not clean_title:
                clean_title = "Playlist"
            folder = os.path.join(self.download_destination, clean_title[:60])
        else:
            folder = self.download_destination
        os.makedirs(folder, exist_ok=True)
        return folder

    def _get_playlist_format_params(self):
        fmt_choice = self.playlist_format_menu.get()
        if "MP3" in fmt_choice:
            return "audio", "bestaudio/best", "mp3", "MP3 320k"
        elif "M4A" in fmt_choice:
            return "audio", "bestaudio/best", "m4a", "M4A Audio"
        else:
            # MP4 Video
            qual_choice = self.playlist_quality_menu.get()
            if "1080p" in qual_choice:
                fid = "bestvideo[height<=1080]+bestaudio/best"
                lbl = "1080p Full HD"
            elif "720p" in qual_choice:
                fid = "bestvideo[height<=720]+bestaudio/best"
                lbl = "720p HD"
            elif "480p" in qual_choice:
                fid = "bestvideo[height<=480]+bestaudio/best"
                lbl = "480p"
            elif "360p" in qual_choice:
                fid = "bestvideo[height<=360]+bestaudio/best"
                lbl = "360p"
            else:
                fid = "best"
                lbl = "Best Available"
            return "video", fid, "mp4", lbl

    def start_playlist_download(self):
        if not self.playlist_data or not self.playlist_data.get('videos'):
            return

        selected_indices = [idx for idx, v in self.playlist_vars.items() if v.get()]
        if not selected_indices:
            self.playlist_status_lbl.configure(text="Please select at least one video to download.", text_color="#fbbf24")
            return

        self.playlist_batch_active = True
        self.playlist_dl_btn.pack_forget()
        self.playlist_stop_btn.pack(side="right", padx=(0, 10))

        # Show bottom dock
        self.bottom_dock.grid(row=1, column=1, sticky="ew", padx=16, pady=(4, 14))

        target_folder = self._get_playlist_download_folder()
        dl_type, format_id, ext, quality_label = self._get_playlist_format_params()
        auth_config = self._get_auth_config()

        def batch_worker():
            total = len(selected_indices)
            for step, idx in enumerate(selected_indices):
                if not self.playlist_batch_active:
                    break

                item = self.playlist_data['videos'][idx]
                if item.get('status') == 'Completed':
                    continue

                u = item['url']
                v_title = item.get('title', f"Video #{idx+1}")

                self.after(0, lambda s=step+1, tot=total, t=v_title: (
                    self.dock_title_lbl.configure(text=f"[{s}/{tot}] {t[:40]}... [{quality_label}]"),
                    self.dock_status_lbl.configure(text="Initializing download with FFmpeg..."),
                    self.dock_percent_lbl.configure(text="0%"),
                    self.dock_progress.set(0.0)
                ))

                t_id = ytdlp_service.start_download_task(
                    url=u,
                    download_type=dl_type,
                    format_id=format_id,
                    audio_ext=ext,
                    auth_config=auth_config,
                    quality_label=quality_label,
                    destination_dir=target_folder
                )
                self.active_task_id = t_id
                self.tracking_active = True

                while self.playlist_batch_active:
                    t = ytdlp_service.get_task_status(t_id)
                    if not t:
                        break
                    st = t.get('status')
                    pct = t.get('progress', 0.0)
                    speed = t.get('speed', '--')
                    eta = t.get('eta', '--')

                    self.after(0, lambda s=st, p=pct, sp=speed, it=item: self._update_playlist_item_status(it, s, p, sp))
                    self.after(0, lambda p=pct/100.0, pi=int(pct), sp=speed, e=eta, s=st: self._update_dock_ui(p, pi, sp, e, s))

                    if st in ['completed', 'error', 'cancelled']:
                        if st == 'completed':
                            item['status'] = 'Completed'
                            self.after(0, lambda it=item: self._on_playlist_item_success(it))
                        elif st == 'error':
                            err = t.get('error', 'Error')
                            item['status'] = 'Failed'
                            self.after(0, lambda it=item, er=err: self._on_playlist_item_error(it, er))
                        break
                    time.sleep(0.5)

                if not self.playlist_batch_active:
                    ytdlp_service.cancel_task(t_id)
                    break

            # Batch ended
            self.playlist_batch_active = False
            self.active_task_id = None
            self.after(0, lambda: (
                self.playlist_stop_btn.pack_forget(),
                self.playlist_dl_btn.pack(side="right", padx=(0, 10)),
                self.dock_status_lbl.configure(text=f"Batch complete! Saved into: {os.path.basename(target_folder)}"),
                self.open_custom_downloads_folder(target_folder)
            ))

        threading.Thread(target=batch_worker, daemon=True).start()

    def stop_playlist_batch(self):
        self.playlist_batch_active = False
        if self.active_task_id:
            ytdlp_service.cancel_task(self.active_task_id)
        self.dock_status_lbl.configure(text="Batch download stopped by user.")
        self.playlist_stop_btn.pack_forget()
        self.playlist_dl_btn.pack(side="right", padx=(0, 10))

    def start_single_playlist_video_download(self, item_index):
        if not self.playlist_data or item_index >= len(self.playlist_data.get('videos', [])):
            return

        item = self.playlist_data['videos'][item_index]
        u = item['url']
        v_title = item.get('title', f"Video #{item_index+1}")

        target_folder = self._get_playlist_download_folder()
        dl_type, format_id, ext, quality_label = self._get_playlist_format_params()
        auth_config = self._get_auth_config()

        # Update button to downloading state
        btn = item.get('dl_btn')
        if btn:
            btn.configure(text="Downloading...", state="disabled", fg_color="#78350f")

        self.bottom_dock.grid(row=1, column=1, sticky="ew", padx=16, pady=(4, 14))
        self.dock_title_lbl.configure(text=f"Downloading: {v_title[:45]}... [{quality_label}]")
        self.dock_status_lbl.configure(text="Initializing download with FFmpeg...")
        self.dock_percent_lbl.configure(text="0%")
        self.dock_progress.set(0.0)

        def single_worker():
            t_id = ytdlp_service.start_download_task(
                url=u,
                download_type=dl_type,
                format_id=format_id,
                audio_ext=ext,
                auth_config=auth_config,
                quality_label=quality_label,
                destination_dir=target_folder
            )
            self.active_task_id = t_id
            self.tracking_active = True

            while True:
                t = ytdlp_service.get_task_status(t_id)
                if not t:
                    break
                st = t.get('status')
                pct = t.get('progress', 0.0)
                speed = t.get('speed', '--')
                eta = t.get('eta', '--')

                self.after(0, lambda s=st, p=pct, sp=speed, it=item: self._update_playlist_item_status(it, s, p, sp))
                self.after(0, lambda p=pct/100.0, pi=int(pct), sp=speed, e=eta, s=st: self._update_dock_ui(p, pi, sp, e, s))

                if st in ['completed', 'error', 'cancelled']:
                    self.tracking_active = False
                    if st == 'completed':
                        item['status'] = 'Completed'
                        self.after(0, lambda it=item: self._on_playlist_item_success(it))
                        self.after(0, lambda f=target_folder: self.open_custom_downloads_folder(f))
                    elif st == 'error':
                        err = t.get('error', 'Error')
                        item['status'] = 'Failed'
                        self.after(0, lambda it=item, er=err: self._on_playlist_item_error(it, er))
                    break
                time.sleep(0.5)

        threading.Thread(target=single_worker, daemon=True).start()

    def _update_playlist_item_status(self, item, status, pct, speed):
        lbl = item.get('status_lbl')
        if lbl:
            if status == 'downloading':
                lbl.configure(text=f"{int(pct)}% ({speed})", text_color="#38bdf8")
            elif status == 'processing':
                lbl.configure(text="Merging...", text_color="#fbbf24")
            elif status == 'completed':
                lbl.configure(text="✓ Done", text_color="#34d399")
            elif status == 'error':
                lbl.configure(text="Failed", text_color="#f87171")

    def _on_playlist_item_success(self, item):
        if 'dl_btn' in item and item['dl_btn']:
            item['dl_btn'].configure(text="✓ Done", state="disabled", fg_color="#064e3b")
        if 'status_lbl' in item and item['status_lbl']:
            item['status_lbl'].configure(text="✓ Saved", text_color="#34d399")
        self.dock_status_lbl.configure(text=f"✓ Downloaded: {item['title'][:40]}")

    def _on_playlist_item_error(self, item, err):
        if 'status_lbl' in item and item['status_lbl']:
            item['status_lbl'].configure(text="Failed", text_color="#f87171")
        if 'dl_btn' in item and item['dl_btn']:
            item['dl_btn'].configure(text="Retry", state="normal", fg_color="#1f2937")
        self.dock_status_lbl.configure(text=f"Error: {err}")

    def open_custom_downloads_folder(self, folder_path):
        try:
            if folder_path and os.path.exists(folder_path):
                os.startfile(folder_path)
            else:
                self.open_downloads_folder()
        except Exception:
            self.open_downloads_folder()

    # ==========================================
    # LOGIC: MULTI-DOWNLOAD MANAGER & PROGRESS
    # ==========================================
    def start_download(self, url, dl_type, format_id, ext, quality_label, format_key, btn=None, custom_title=None, http_headers=None):
        if btn:
            btn.configure(text="Downloading...", state="disabled", fg_color="#78350f")

        self.format_states[format_key] = 'downloading'
        title = custom_title or (self.current_video_data.get('title', 'Video') if self.current_video_data else 'Video')
        auth_config = self._get_auth_config()

        task_id = ytdlp_service.start_download_task(
            url=url,
            download_type=dl_type,
            format_id=format_id,
            audio_ext=ext,
            auth_config=auth_config,
            quality_label=quality_label,
            destination_dir=self.download_destination,
            title=title,
            http_headers=http_headers
        )

        self._create_task_dock_card(task_id, title, quality_label, format_key, btn)
        threading.Thread(target=self._monitor_task_progress, args=(task_id,), daemon=True).start()
        return task_id

    def _create_task_dock_card(self, task_id, title, quality_label, format_key=None, btn=None):
        self.bottom_dock.grid(row=1, column=1, sticky="ew", padx=16, pady=(4, 14))

        card = ctk.CTkFrame(self.dock_tasks_scroll, fg_color="#030712", corner_radius=8, border_width=1, border_color="#1f2937")
        card.pack(fill="x", padx=4, pady=3)

        # Row 1: Title + Quality badge on left, Percent on right
        r1 = ctk.CTkFrame(card, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(6, 2))

        t_display = (title[:60] + '...') if len(title) > 60 else title
        title_lbl = ctk.CTkLabel(
            r1,
            text=f"🎬 {t_display}  [{quality_label}]",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f8fafc",
            anchor="w"
        )
        title_lbl.pack(side="left")

        pct_lbl = ctk.CTkLabel(
            r1,
            text="0%",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f59e0b"
        )
        pct_lbl.pack(side="right")

        # Row 2: Progress bar
        prog_bar = ctk.CTkProgressBar(card, height=8, progress_color="#ef4444")
        prog_bar.set(0.0)
        prog_bar.pack(fill="x", padx=10, pady=(2, 4))

        # Row 3: Status / Speed / ETA on left, Action buttons on right
        r3 = ctk.CTkFrame(card, fg_color="transparent")
        r3.pack(fill="x", padx=10, pady=(0, 6))

        status_lbl = ctk.CTkLabel(
            r3,
            text="Connecting & preparing download...",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w"
        )
        status_lbl.pack(side="left")

        cancel_btn = ctk.CTkButton(
            r3,
            text="✕ Cancel",
            width=70,
            height=26,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color="#991b1b",
            hover_color="#7f1d1d",
            command=lambda tid=task_id: self._on_card_cancel_clicked(tid)
        )
        cancel_btn.pack(side="right", padx=(4, 0))

        restart_btn = ctk.CTkButton(
            r3,
            text="🔄 Restart",
            width=75,
            height=26,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color="#374151",
            hover_color="#4b5563",
            command=lambda tid=task_id: self._on_card_restart_clicked(tid)
        )
        restart_btn.pack(side="right", padx=(4, 0))

        pause_btn = ctk.CTkButton(
            r3,
            text="⏸ Pause",
            width=70,
            height=26,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color="#1f2937",
            hover_color="#374151",
            command=lambda tid=task_id: self._on_card_pause_resume_clicked(tid)
        )
        pause_btn.pack(side="right", padx=(4, 0))

        open_btn = ctk.CTkButton(
            r3,
            text="▶ Open File",
            width=85,
            height=26,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color="#059669",
            hover_color="#047857"
        )

        self.active_tasks[task_id] = {
            'card': card,
            'title_lbl': title_lbl,
            'pct_lbl': pct_lbl,
            'prog_bar': prog_bar,
            'status_lbl': status_lbl,
            'cancel_btn': cancel_btn,
            'restart_btn': restart_btn,
            'pause_btn': pause_btn,
            'open_btn': open_btn,
            'format_key': format_key,
            'btn': btn,
            'is_running': True
        }
        self._update_dock_count()

    def _monitor_task_progress(self, task_id):
        while True:
            task_info = self.active_tasks.get(task_id)
            if not task_info or not task_info.get('is_running'):
                break

            task = ytdlp_service.get_task_status(task_id)
            if not task:
                break

            status = task.get('status')
            self.after(0, lambda tid=task_id, t=task: self._update_task_ui(tid, t))

            if status in ['completed', 'cancelled']:
                task_info['is_running'] = False
                break

            time.sleep(0.5)

    def _update_task_ui(self, task_id, task):
        ui = self.active_tasks.get(task_id)
        if not ui:
            return

        status = task.get('status')
        pct = task.get('progress', 0.0)
        pct_int = int(pct)
        speed = task.get('speed', '')
        eta = task.get('eta', '')
        file_path = task.get('file_path')

        if status == 'downloading':
            ui['prog_bar'].set(pct / 100.0)
            ui['pct_lbl'].configure(text=f"{pct_int}%", text_color="#f59e0b")
            ui['status_lbl'].configure(
                text=f"⚡ {speed}   •   ETA: {eta}   •   Downloading...",
                text_color="#94a3b8"
            )
            ui['pause_btn'].configure(text="⏸ Pause", fg_color="#1f2937", hover_color="#374151")

        elif status == 'processing':
            ui['prog_bar'].set(0.99)
            ui['pct_lbl'].configure(text="99%", text_color="#38bdf8")
            ui['status_lbl'].configure(
                text="Merging video and audio with FFmpeg...",
                text_color="#38bdf8"
            )

        elif status == 'paused':
            ui['pct_lbl'].configure(text_color="#fbbf24")
            ui['status_lbl'].configure(
                text=f"⏸ Paused at {pct_int}%. Click Resume to continue.",
                text_color="#fbbf24"
            )
            ui['pause_btn'].configure(text="▶ Resume", fg_color="#059669", hover_color="#047857")

        elif status == 'completed':
            ui['prog_bar'].set(1.0)
            ui['prog_bar'].configure(progress_color="#10b981")
            ui['pct_lbl'].configure(text="100%", text_color="#34d399")
            size_str = task.get('filesize_str', '')
            ui['status_lbl'].configure(
                text=f"✓ Download complete! Saved ({size_str})",
                text_color="#34d399"
            )
            ui['pause_btn'].pack_forget()
            ui['restart_btn'].pack_forget()
            ui['cancel_btn'].configure(text="✕ Dismiss", fg_color="#1e293b", hover_color="#334155")
            if file_path and os.path.exists(file_path):
                ui['open_btn'].configure(command=lambda fp=file_path: self._open_file(fp))
                ui['open_btn'].pack(side="right", padx=(4, 0))

            fk = ui.get('format_key')
            if fk:
                self.format_states[fk] = 'completed'
            fmt_btn = ui.get('btn')
            if fmt_btn:
                try:
                    fmt_btn.configure(text="✓ Downloaded", state="normal", fg_color="#064e3b")
                except Exception:
                    pass
            self._update_dock_count()

        elif status == 'error':
            err = task.get('error', 'Error occurred')
            ui['pct_lbl'].configure(text_color="#ef4444")
            ui['status_lbl'].configure(
                text=f"⚠️ {err[:65]}",
                text_color="#f87171"
            )
            ui['pause_btn'].configure(text="▶ Resume", fg_color="#059669", hover_color="#047857")
            fk = ui.get('format_key')
            if fk:
                self.format_states[fk] = 'idle'
            fmt_btn = ui.get('btn')
            if fmt_btn:
                try:
                    fmt_btn.configure(text="⬇ Download", state="normal", fg_color="#1f2937")
                except Exception:
                    pass
            self._update_dock_count()

    def _on_card_pause_resume_clicked(self, task_id):
        task = ytdlp_service.get_task_status(task_id)
        if not task:
            return
        status = task.get('status')
        if status in ['downloading', 'queued']:
            ytdlp_service.pause_task(task_id)
            ui = self.active_tasks.get(task_id)
            if ui:
                ui['status_lbl'].configure(text="Pausing...", text_color="#fbbf24")
                ui['pause_btn'].configure(text="▶ Resume", fg_color="#059669")
        elif status in ['paused', 'error']:
            ui = self.active_tasks.get(task_id)
            if ui:
                ui['status_lbl'].configure(text="Resuming download...", text_color="#38bdf8")
                ui['pause_btn'].configure(text="⏸ Pause", fg_color="#1f2937")
                ui['is_running'] = True
            ytdlp_service.resume_task(task_id)
            threading.Thread(target=self._monitor_task_progress, args=(task_id,), daemon=True).start()

    def _on_card_restart_clicked(self, task_id):
        ui = self.active_tasks.get(task_id)
        if ui:
            ui['status_lbl'].configure(text="Restarting from beginning (0%)...", text_color="#fbbf24")
            ui['prog_bar'].set(0.0)
            ui['pct_lbl'].configure(text="0%", text_color="#f59e0b")
            ui['pause_btn'].configure(text="⏸ Pause", fg_color="#1f2937")
            ui['is_running'] = True
        ytdlp_service.restart_task(task_id)
        threading.Thread(target=self._monitor_task_progress, args=(task_id,), daemon=True).start()

    def _on_card_cancel_clicked(self, task_id):
        ytdlp_service.cancel_task(task_id)
        self._remove_task_card(task_id)

    def _remove_task_card(self, task_id):
        ui = self.active_tasks.pop(task_id, None)
        if ui:
            ui['is_running'] = False
            fk = ui.get('format_key')
            if fk and self.format_states.get(fk) == 'downloading':
                self.format_states[fk] = 'idle'
            btn = ui.get('btn')
            if btn:
                try:
                    btn.configure(text="⬇ Download MP4", state="normal", fg_color="#1f2937")
                except Exception:
                    pass
            try:
                ui['card'].destroy()
            except Exception:
                pass
        self._update_dock_count()

    def _clear_completed_dock_tasks(self):
        to_remove = []
        for tid, ui in list(self.active_tasks.items()):
            t = ytdlp_service.get_task_status(tid)
            if t and t.get('status') in ['completed', 'cancelled']:
                to_remove.append(tid)
        for tid in to_remove:
            self._remove_task_card(tid)

    def _update_dock_count(self):
        active_count = 0
        completed_count = 0
        for tid in self.active_tasks:
            t = ytdlp_service.get_task_status(tid)
            if t:
                st = t.get('status')
                if st in ['downloading', 'queued', 'paused', 'processing']:
                    active_count += 1
                elif st == 'completed':
                    completed_count += 1
        
        total = len(self.active_tasks)
        if total == 0:
            self.bottom_dock.grid_forget()
        else:
            txt = f"{active_count} active"
            if completed_count > 0:
                txt += f", {completed_count} finished"
            self.dock_count_lbl.configure(text=txt)

    def _open_file(self, file_path):
        if file_path and os.path.exists(file_path):
            try:
                os.startfile(file_path)
            except Exception:
                webbrowser.open(file_path)

    def cancel_active_download(self):
        for tid in list(self.active_tasks.keys()):
            ytdlp_service.cancel_task(tid)
            self._remove_task_card(tid)
        self.bottom_dock.grid_forget()

    def _update_dock_ui(self, pct, pct_int, speed, eta, status):
        # Kept for compatibility with batch/playlist loops
        pass

    def _on_download_complete(self, format_key, btn):
        if format_key:
            self.format_states[format_key] = 'completed'
        if btn:
            try:
                btn.configure(text="✓ Downloaded", state="normal", fg_color="#064e3b")
            except Exception:
                pass

    def _on_download_error(self, format_key, btn, err):
        if format_key:
            self.format_states[format_key] = 'idle'
        if btn:
            try:
                btn.configure(text="⬇ Download MP4", state="normal", fg_color="#1f2937")
            except Exception:
                pass

if __name__ == "__main__":
    try:
        app = ModernYouTubeDownloader()
        app.mainloop()
    except Exception as e:
        with open(os.path.join(APP_DIR, "crash_log.txt"), "w") as f:
            import traceback
            traceback.print_exc(file=f)
