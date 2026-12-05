"""三国杀助手的玩法页签和共用设备控制。"""

import argparse
from collections import deque
import ctypes
import json
import os
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from .__main__ import DATA
from .adb import DeviceError
from .daily import AccountStore
from .daily_ui import DailyPage
from .desktop import describe
from .desktop_focus import EmulatorFocus
from .diagnostics import diagnose, diagnostic_log, format_diagnostic, record_diagnostic
from .embedded import EmbeddedPage
from .emulators import AUTO, CLIENTS, installed_emulators
from .gui import Window


PAGES = ("日常", "阿超钓鱼", "七步杀", "屯田", "鸣谢")
CURRENT_ACCOUNT = "当前账号"


class Assistant:
    def __init__(self, root, *, tab="七步杀", stage=None):
        self.root = root
        self.events = Queue()
        self.owner = None
        self.stop_owner = None
        self.closing = False
        self.refreshing = False
        self.latest_incident = None
        self.incident_window = None
        self.device_choice = tk.StringVar(value=AUTO)
        self.client = tk.StringVar(value=AUTO)
        self.device_status = tk.StringVar(value="等待连接")
        self.store = AccountStore()
        self.emulator_focus = EmulatorFocus()
        self.selected_player = None
        self.account_label = tk.StringVar(value=CURRENT_ACCOUNT)
        self.account_choices = {}
        self.account_boxes = []
        self.applying_profile = False
        root.title("三国杀助手")
        root.geometry("1040x775" if tab == "日常" else "1000x760")
        root.minsize(920, 650)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.callback_error
        self.build_banner()
        self.bar = ttk.Frame(root, padding=(10, 4))
        self.bar.pack(fill="x")
        ttk.Label(self.bar, text="模拟器").pack(side="left", padx=(0, 4))
        self.emulator_box = ttk.Combobox(self.bar, values=(AUTO, "雷电", "MuMu"), textvariable=self.device_choice,
                                         state="readonly", width=8)
        self.emulator_box.pack(side="left", padx=(0, 9))
        describe(self.emulator_box, "自动识别已打开三国杀的模拟器。指定雷电或 MuMu 后，运行时可启动所选项。")
        ttk.Label(self.bar, text="客户端").pack(side="left", padx=(0, 4))
        self.client_box = ttk.Combobox(self.bar, values=(AUTO, *CLIENTS), textvariable=self.client,
                                       state="readonly", width=8)
        self.client_box.pack(side="left", padx=(0, 8))
        describe(self.client_box, "自动使用当前三国杀渠道，也可指定官方版、九游或 OPPO。四个页签共用这个选择。")
        self.refresh_button = ttk.Button(self.bar, text="刷新设备", command=self.refresh)
        self.refresh_button.pack(side="left", padx=(0, 8))
        self.status_bar = ttk.Frame(root, padding=(10, 1))
        self.status_bar.pack(fill="x")
        ttk.Label(self.status_bar, textvariable=self.device_status, style="Muted.TLabel").pack(side="left")
        self.run_status = tk.StringVar(value="空闲")
        self.help_button = ttk.Button(self.status_bar, text="故障排查", command=self.show_diagnostics)
        self.help_button.pack(side="right", padx=(9, 0))
        describe(self.help_button, "查看上次异常的原因和排查方法，也可复制详情用于反馈。")
        ttk.Label(self.status_bar, textvariable=self.run_status, style="Section.TLabel").pack(side="right")

        self.content = ttk.Frame(root)
        self.content.pack(fill="both", expand=True, padx=10, pady=(3, 9))
        self.frames = {name: ttk.Frame(self.content) for name in PAGES}
        self.seven = Window(root, initial_stage=stage, host=self, parent=self.frames["七步杀"])
        style = ttk.Style(root)
        style.layout("Nav.TButton", [("Button.border", {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]}),
        ]})])
        style.configure("Nav.TButton", padding=(10, 5), background="#E7EAF5", foreground="#33415E")
        style.layout("Selected.Nav.TButton", style.layout("Nav.TButton"))
        style.configure("Selected.Nav.TButton", background="#F5DCEB", foreground="#682D55")
        self.nav = {}
        for name in reversed(PAGES):
            button = self.nav[name] = ttk.Button(self.bar, text=name, style="Nav.TButton",
                                                 command=lambda page=name: self.show_tab(page))
            button.pack(side="right", padx=(3, 0))
        self.daily = DailyPage(self, self.frames["日常"])
        fish_controls = ttk.Frame(self.frames["阿超钓鱼"], padding=(8, 1))
        fish_controls.pack(fill="x")
        ttk.Label(fish_controls, text="角色").pack(side="left", padx=(0, 5))
        self.account_picker(fish_controls).pack(side="left")
        self.pages = {"日常": self.daily, "阿超钓鱼": EmbeddedPage(self, self.frames["阿超钓鱼"], "阿超钓鱼", "fishing"),
                      "屯田": EmbeddedPage(self, self.frames["屯田"], "屯田", "farm")}
        self.build_credits(self.frames["鸣谢"])
        for variable in (self.client, self.device_choice):
            variable.trace_add("write", lambda *_: self.update_selection())
        self.tab = None
        self.reload_accounts()
        self.show_tab("阿超钓鱼" if tab == "钓鱼" else tab)
        root.after(100, self.tick)
        self.refresh()

    def build_banner(self):
        self.banner = tk.Canvas(self.root, height=108, highlightthickness=0, bg="#E7EAF5")
        self.banner.pack(fill="x")
        with Image.open(DATA / "ui" / "assistant_banner.png") as image:
            source = image.convert("RGB")
        item = self.banner.create_image(0, 0, anchor="nw")

        def resize(event):
            shown = ImageOps.fit(source, (max(1, event.width), max(1, event.height)),
                                 Image.Resampling.LANCZOS, centering=(.5, .19))
            self.banner_photo = ImageTk.PhotoImage(shown, master=self.root)
            self.banner.itemconfigure(item, image=self.banner_photo)

        self.banner.bind("<Configure>", resize)
        if os.name == "nt":
            icon = str(DATA / "ui" / "dragon_fish.ico")
            self.root.iconbitmap(default=icon)
            self.root.iconbitmap(icon)

    def active_page(self):
        return self.pages.get(self.tab)

    def show_tab(self, name):
        if self.tab == name:
            return
        if self.tab is not None:
            self.frames[self.tab].pack_forget()
            self.nav[self.tab].configure(style="Nav.TButton")
        self.tab = name
        self.frames[name].pack(fill="both", expand=True)
        self.nav[name].configure(style="Selected.Nav.TButton")
        page = self.active_page()
        if isinstance(page, EmbeddedPage):
            page.open()
        self.resize_for_tab()

    def resize_for_tab(self):
        page = self.active_page()
        minimum = page.minimum if isinstance(page, EmbeddedPage) else None
        if minimum:
            width, height = minimum
            chrome = (self.bar.winfo_reqheight() + self.status_bar.winfo_reqheight()
                      + self.banner.winfo_reqheight() + 16)
            height = min(max(650, height + chrome), self.root.winfo_screenheight() - 70)
            width = min(max(920, width + 28), self.root.winfo_screenwidth() - 32)
            self.root.minsize(width, height)
            if self.root.state() == "normal" and (width > self.root.winfo_width() or height > self.root.winfo_height()):
                width = max(width, self.root.winfo_width())
                height = max(height, self.root.winfo_height())
                x = min(self.root.winfo_x(), self.root.winfo_screenwidth() - width - 8)
                y = min(self.root.winfo_y(), self.root.winfo_screenheight() - height - 50)
                self.root.geometry(f"{width}x{height}{x:+d}{y:+d}")
        else:
            self.root.minsize(920, 650)

    def update_selection(self):
        if self.applying_profile:
            return
        self.select_account(None)

    def account_picker(self, parent):
        box = ttk.Combobox(parent, state="readonly", width=16, textvariable=self.account_label,
                           values=(CURRENT_ACCOUNT, *self.account_choices))
        box.bind("<<ComboboxSelected>>", lambda _event: self.select_account(self.account_choices.get(self.account_label.get())))
        self.account_boxes.append(box)
        return box

    def reload_accounts(self, player=None):
        try:
            profiles = self.store.all()
        except (OSError, ValueError) as error:
            self.note_incident(diagnose(error, mode="日常", code="SGS-402"))
            profiles = {}
        self.account_choices = {}
        for index, (key, profile) in enumerate(profiles.items(), 1):
            label = profile.get("nickname") or f"未命名账号 {index}"
            if label == CURRENT_ACCOUNT or label in self.account_choices:
                label = f"{label}（{profile.get('channel') or '角色'} {index}）"
            while label in self.account_choices:
                label += "·"
            self.account_choices[label] = key
        for box in self.account_boxes:
            box.configure(values=(CURRENT_ACCOUNT, *self.account_choices))
        self.select_account(player, profiles=profiles)

    def select_account(self, player, *, profiles=None):
        profile = (profiles.get(player, {}) if profiles is not None else self.store.get(player)) if player else {}
        self.selected_player = player if profile else None
        self.account_label.set(next((name for name, key in self.account_choices.items() if key == self.selected_player),
                                    CURRENT_ACCOUNT))
        self.applying_profile = True
        try:
            if profile.get("emulator") in ("雷电", "MuMu"):
                self.device_choice.set(profile["emulator"])
            if profile.get("channel") in CLIENTS:
                self.client.set(profile["channel"])
        finally:
            self.applying_profile = False
        for page in self.pages.values():
            if isinstance(page, EmbeddedPage):
                page.selection()
        self.daily.selection_changed(self.selected_player, profile)
        self.seven.show_account_progress(profile.get("seven"))

    def account_route(self):
        player = self.selected_player
        profile = self.store.get(player) if player else {}
        return player, profile.get("instance_index")

    def build_credits(self, panel):
        body = ttk.Frame(panel, padding=(21, 15))
        body.place(relx=.5, rely=.45, anchor="center")
        ttk.Label(body, text="鸣谢", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        ttk.Label(body, text="此脚本由 02berry 开发", style="Section.TLabel").pack(anchor="w")
        declaration = ttk.Frame(body)
        declaration.pack(anchor="w", pady=(8, 11))
        for size, weight, color in ((11, "normal", "#8D3B64"), (15, "bold", "#9B315F"), (22, "bold", "#B72968")):
            ttk.Label(declaration, text="永久免费", font=("Microsoft YaHei UI", size, weight),
                      foreground=color).pack(side="left", padx=(0, 7), anchor="s")
        lines = ("B站、抖音同名", "本人唯一 QQ：1143644669", "交流群：1130756557",
                 "可在群内获取最新版软件。目前处于开发前期，难免会有 bug，欢迎在群内反馈！")
        for line in lines:
            ttk.Label(body, text=line, wraplength=350, justify="left").pack(anchor="w", pady=(0, 5))

    def acquire(self, name, stop):
        if self.owner is not None or self.closing:
            return False
        self.owner, self.stop_owner = name, stop
        self.run_status.set(f"{name}运行中")
        self.set_busy()
        return True

    def release(self, name):
        if self.owner == name:
            self.owner = self.stop_owner = None
            self.run_status.set("空闲")
            self.set_busy()

    def set_busy(self):
        state = "disabled" if self.owner else "readonly"
        self.emulator_box.configure(state=state)
        self.client_box.configure(state=state)
        for box in self.account_boxes:
            box.configure(state=state)
        self.refresh_button.configure(state="disabled" if self.owner or self.refreshing else "normal")
        self.seven.start_button.configure(state="normal" if self.seven.can_start() else "disabled")
        self.seven.single_button.configure(state="normal" if self.seven.viewing and self.seven.can_start() else "disabled")
        self.daily.set_busy(self.owner)

    def refresh(self):
        if self.owner or self.refreshing:
            return
        self.refreshing = True
        self.set_busy()
        self.device_status.set("正在查找模拟器")

        def discover():
            try:
                names = installed_emulators()
                message = "已发现 " + "、".join(names) if names else "未找到雷电或 MuMu"
            except DeviceError as error:
                message = str(error)
            self.events.put((None, "devices", message))

        Thread(target=discover, daemon=True).start()

    def callback_error(self, _kind, error, _traceback):
        current = getattr(self, "tab", None) or "助手"
        self.note_incident(diagnose(error, mode=current, emulator=self.device_choice.get()))

    def note_incident(self, item):
        self.latest_incident = item
        record_diagnostic(item)
        if self.incident_window is not None and self.incident_window.winfo_exists():
            self.fill_diagnostics()

    def fill_diagnostics(self):
        latest = self.latest_incident
        path = diagnostic_log()
        if latest is None:
            try:
                with path.open(encoding="utf-8") as history:
                    latest = json.loads(deque(history, maxlen=1)[0])
            except (OSError, ValueError, IndexError):
                pass
        body = (f"{latest['time']} · {latest['mode']} {latest['emulator']}\n{format_diagnostic(latest)}"
                if latest else "暂无异常记录。")
        if latest and latest.get("step"):
            body += f"\n现场  {latest['step']}"
        self.copy_incident = body
        readable = (f"{latest['title']}\n{latest['detail']}\n\n{latest['action']}"
                    if latest else "暂无异常记录。运行遇到问题时，这里会显示原因和排查方法。")
        self.incident_text.configure(state="normal")
        self.incident_text.delete("1.0", "end")
        self.incident_text.insert("1.0", readable)
        self.incident_text.configure(state="disabled")

    def show_diagnostics(self):
        if self.incident_window is not None and self.incident_window.winfo_exists():
            self.incident_window.lift()
            return
        panel = self.incident_window = tk.Toplevel(self.root)
        panel.title("故障排查")
        panel.transient(self.root)
        panel.geometry(f"720x530+{self.root.winfo_x()+30}+{self.root.winfo_y()+40}")
        box = ttk.Frame(panel, padding=12)
        box.pack(fill="both", expand=True)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(0, 8))

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.copy_incident)

        def open_file():
            if diagnostic_log().exists():
                os.startfile(diagnostic_log())

        ttk.Button(row, text="复制最新错误", command=copy).pack(side="left")
        ttk.Button(row, text="打开本地记录", command=open_file).pack(side="left", padx=7)
        text = self.incident_text = tk.Text(box, wrap="word", padx=9, pady=8, font=("Microsoft YaHei UI", 10))
        scroll = ttk.Scrollbar(box, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        self.fill_diagnostics()

    def tick(self):
        self.emulator_focus.update()
        try:
            for _ in range(120):
                name, kind, value = self.events.get_nowait()
                if kind == "devices":
                    self.refreshing = False
                    if self.owner is None:
                        self.device_status.set(value)
                    self.set_busy()
                else:
                    self.pages[name].handle(kind, value)
        except Empty:
            pass
        if self.closing and self.owner is None and not any(
            isinstance(page, EmbeddedPage) and page.child is not None for page in self.pages.values()
        ):
            self.root.destroy()
        else:
            self.root.after(100, self.tick)

    def close(self):
        self.closing = True
        if self.stop_owner is not None:
            self.stop_owner()
        for page in self.pages.values():
            if isinstance(page, EmbeddedPage):
                page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tab", choices=(*PAGES, "钓鱼"), default="七步杀")
    parser.add_argument("--preview-stage", type=int)
    parser.add_argument("--emulator", choices=(AUTO, "雷电", "MuMu"), default=AUTO)
    parser.add_argument("--client", choices=(AUTO, *CLIENTS), default=AUTO)
    parser.add_argument("--inspect-account", action="store_true", help="打开日常页并读取当前账号档案")
    args = parser.parse_args()
    if os.name == "nt":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("02berry.SanguoshaAssistant")
    root = tk.Tk()
    try:
        app = Assistant(root, tab="日常" if args.inspect_account else args.tab, stage=args.preview_stage)
    except Exception as error:
        item = diagnose(error, mode="助手")
        record_diagnostic(item)
        root.withdraw()
        messagebox.showerror("三国杀助手启动失败", format_diagnostic(item), parent=root)
        root.destroy()
        return
    app.device_choice.set(args.emulator)
    app.client.set(args.client)
    if args.inspect_account:
        root.after(300, lambda: app.daily.start(inspect=True))
    root.mainloop()


if __name__ == "__main__":
    main()
