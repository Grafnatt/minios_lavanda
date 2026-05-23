from __future__ import annotations

from dataclasses import dataclass
import json
import os  # Добавлено для генерации криптографически стойкой соли
from pathlib import Path
import random
import time
import hashlib
import tkinter as tk
from tkinter import messagebox, ttk


@dataclass(frozen=True)
class ProcessDefinition:
    name: str
    category: str
    base_cpu: int
    description: str
    icon_file: str
    icon_fallback: str


@dataclass
class ProcessInstance:
    pid: int
    definition: ProcessDefinition
    status: str = "Running"
    window: tk.Toplevel | None = None
    taskbar_btn: tk.Button | None = None


class MiniOSApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Мини-ОС")
        self.root.geometry("1180x720")
        self.root.minsize(1024, 640)

        # Сиреневая палитра
        self.bg_desktop = "#E8E3F5"
        self.purple_dark = "#4A2E80"
        self.purple_medium = "#6C52A3"
        self.purple_light = "#F5F2FA"

        self.root.configure(bg=self.bg_desktop)

        self.root.protocol("WM_DELETE_WINDOW", self._on_desktop_close)

        self.process_catalog = [
            ProcessDefinition("Диспетчер задач", "Система", 14, "Список и управление процессами", "task_manager.png",
                              "📊"),
            ProcessDefinition("Монитор системы", "Система", 12, "График загрузки CPU", "monitor.png", "📈"),
            ProcessDefinition("Журнал событий", "Система", 5, "Логи действий системы", "logs.png", "📜"),
            ProcessDefinition("Блокнот", "Приложение", 6, "Текстовый редактор", "notepad.png", "📝"),
            ProcessDefinition("Персонализация", "Система", 4, "Смена фона рабочего стола", "settings.png", "🎨"),
        ]

        self.users_file = Path(__file__).parent / "users_db.json"
        self.users_database = self._load_users()
        self.running_processes: list[ProcessInstance] = []
        self.log_messages: list[str] = []
        self.pid_counter = 1000
        self.current_user = "Гость"

        self.notepad_shared_text = "Добро пожаловать в Блокнот Мини-ОС!\nЗдесь можно сохранять текст."

        self.cpu_usage = tk.IntVar(value=5)
        self.cpu_history = [0] * 40

        self.process_tree = None
        self.cpu_canvas = None
        self.log_text = None

        self.icons_cache: dict[str, tk.PhotoImage] = {}
        self._load_app_icons()

        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure("Treeview.Heading", background=self.purple_medium, foreground="white",
                             font=("Segoe UI", 9, "bold"))
        self.style.configure("Treeview", background="white", fieldbackground="white", rowheight=24)
        self.style.map("Treeview", background=[("selected", self.purple_medium)])

        self._build_shell()
        self._show_auth_overlay()

        self._update_clock()
        self._schedule_cpu_update()

    def _load_app_icons(self) -> None:
        base_path = Path(__file__).parent
        for item in self.process_catalog:
            img_path = base_path / item.icon_file
            if img_path.exists():
                try:
                    self.icons_cache[item.name] = tk.PhotoImage(file=str(img_path))
                except Exception as e:
                    print(f"Ошибка загрузки {item.icon_file}: {e}")

    def _on_desktop_close(self) -> None:
        if messagebox.askokcancel("Выход", "Вы действительно хотите выйти из Мини-ОС?"):
            self.root.destroy()

    def _hash_password(self, password: str, salt: str) -> str:
        salted_entry = password + salt
        return hashlib.sha256(salted_entry.encode('utf-8')).hexdigest()

    def _generate_salt(self) -> str:
        return os.urandom(16).hex()

    def _load_users(self) -> dict:
        if self.users_file.exists():
            try:
                with open(self.users_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass

        admin_salt = self._generate_salt()
        admin_hash = self._hash_password("admin", admin_salt)

        default_db = {
            "admin": {
                "password_hash": admin_hash,
                "salt": admin_salt,
                "bg_color": "#E8E3F5"
            }
        }
        self._save_users_to_file(default_db)
        return default_db

    def _save_users_to_file(self, db_dict: dict) -> None:
        try:
            with open(self.users_file, "w", encoding="utf-8") as f:
                json.dump(db_dict, f, ensure_ascii=False, indent=4)
        except Exception as e:
            self._log(f"Ошибка сохранения БД пользователей: {e}")

    def _show_auth_overlay(self) -> None:
        self.auth_win = tk.Toplevel(self.root)
        self.auth_win.title("Вход в систему")
        self.auth_win.geometry("360x240")
        self.auth_win.resizable(False, False)
        self.auth_win.configure(bg="#F5F2FA")
        self.auth_win.transient(self.root)
        self.auth_win.grab_set()

        self.auth_win.protocol("WM_DELETE_WINDOW", self.root.destroy)

        tk.Label(self.auth_win, text="Логин:", font=("Segoe UI", 10), bg="#F5F2FA").pack(pady=(20, 2))
        username_entry = ttk.Entry(self.auth_win, font=("Segoe UI", 10), width=25)
        username_entry.pack()

        tk.Label(self.auth_win, text="Пароль:", font=("Segoe UI", 10), bg="#F5F2FA").pack(pady=(10, 2))
        password_entry = ttk.Entry(self.auth_win, font=("Segoe UI", 10), show="*", width=25)
        password_entry.pack()

        def try_login():
            username = username_entry.get().strip()
            password = password_entry.get()

            if username in self.users_database:
                user_data = self.users_database[username]
                user_salt = user_data.get("salt", "")

                computed_hash = self._hash_password(password, user_salt)

                if user_data["password_hash"] == computed_hash:
                    self.current_user = username
                    self.user_status_text.set(f"User: {username}")
                    self.bg_desktop = user_data.get("bg_color", "#E8E3F5")
                    self.root.configure(bg=self.bg_desktop)
                    self._log(f"Успешный вход пользователя: {username}")

                    self.auth_win.protocol("WM_DELETE_WINDOW", lambda: None)
                    self.auth_win.destroy()
                    return

            messagebox.showerror("Ошибка", "Неверный логин или пароль!", parent=self.auth_win)

        btn_frame = tk.Frame(self.auth_win, bg="#F5F2FA")
        btn_frame.pack(pady=20)

        tk.Button(btn_frame, text="Войти", command=try_login, width=12, bg=self.purple_medium, fg="white",
                  relief="flat").grid(row=0, column=0, padx=5)
        tk.Button(btn_frame, text="Регистрация", command=self._show_register_window, width=12, bg="#8E7CC3", fg="white",
                  relief="flat").grid(row=0, column=1, padx=5)

    def _show_register_window(self) -> None:
        reg_win = tk.Toplevel(self.auth_win)
        reg_win.title("Регистрация")
        reg_win.geometry("360x300")
        reg_win.resizable(False, False)
        reg_win.configure(bg="#F5F2FA")
        reg_win.transient(self.auth_win)
        reg_win.grab_set()

        tk.Label(reg_win, text="Придумайте логин:", font=("Segoe UI", 10), bg="#F5F2FA").pack(pady=(15, 2))
        reg_user = ttk.Entry(reg_win, font=("Segoe UI", 10), width=25)
        reg_user.pack()

        tk.Label(reg_win, text="Введите пароль:", font=("Segoe UI", 10), bg="#F5F2FA").pack(pady=(10, 2))
        reg_pass = ttk.Entry(reg_win, font=("Segoe UI", 10), show="*", width=25)
        reg_pass.pack()

        tk.Label(reg_win, text="Повторите пароль:", font=("Segoe UI", 10), bg="#F5F2FA").pack(pady=(10, 2))
        reg_pass_confirm = ttk.Entry(reg_win, font=("Segoe UI", 10), show="*", width=25)
        reg_pass_confirm.pack()

        def register_user():
            username = reg_user.get().strip()
            password = reg_pass.get()
            confirm = reg_pass_confirm.get()

            if not username or not password or not confirm:
                messagebox.showwarning("Внимание", "Заполните все поля!", parent=reg_win)
                return
            if username in self.users_database:
                messagebox.showwarning("Внимание", "Пользователь уже существует!", parent=reg_win)
                return
            if password != confirm:
                messagebox.showerror("Ошибка", "Пароли не совпадают!", parent=reg_win)
                return

            # Генерируем уникальную соль и хэш для нового аккаунта
            new_salt = self._generate_salt()
            new_hash = self._hash_password(password, new_salt)

            self.users_database[username] = {
                "password_hash": new_hash,
                "salt": new_salt,
                "bg_color": "#E8E3F5"
            }
            self._save_users_to_file(self.users_database)
            messagebox.showinfo("Успех", "Регистрация завершена!", parent=reg_win)
            reg_win.destroy()

        tk.Button(reg_win, text="Создать аккаунт", command=register_user, bg=self.purple_dark, fg="white",
                  relief="flat", font=("Segoe UI", 10, "bold"), padx=10, pady=5).pack(pady=20)

    def _logout(self) -> None:
        for proc in list(self.running_processes):
            self._stop_process_by_instance(proc)
        self.current_user = "Гость"
        self.user_status_text.set("User: Гость")
        self.bg_desktop = "#E8E3F5"
        self.root.configure(bg=self.bg_desktop)
        self._log("Пользователь вышел из системы.")
        self._show_auth_overlay()

    #ИНТЕРФЕЙС РАБОЧЕГО СТОЛА
    def _build_shell(self) -> None:
        self.taskbar = tk.Frame(self.root, height=45, bg=self.purple_dark)
        self.taskbar.pack(side="bottom", fill="x")
        self.taskbar.pack_propagate(False)

        self.shortcuts_container = tk.Frame(self.taskbar, bg=self.purple_dark)
        self.shortcuts_container.pack(side="left", fill="both", expand=True, padx=5)

        self.start_btn = tk.Button(
            self.shortcuts_container, text="Пуск", bg="#AA99EC", fg="black", font=("Segoe UI", 10, "bold"),
            relief="flat", command=self._toggle_start_menu, width=8, cursor="hand2"
        )
        self.start_btn.pack(side="left", padx=5, pady=5)

        self.user_status_text = tk.StringVar(value=f"User: {self.current_user}")
        lbl_user = tk.Label(self.shortcuts_container, textvariable=self.user_status_text, fg="white",
                            bg=self.purple_dark, font=("Segoe UI", 10))
        lbl_user.pack(side="left", padx=10)

        lbl_sep = tk.Label(self.shortcuts_container, text="|", fg="#6C52A3", bg=self.purple_dark, font=("Segoe UI", 12))
        lbl_sep.pack(side="left", padx=5)

        self.clock_text = tk.StringVar(value="00.00.0000 00:00:00")
        lbl_clock = tk.Label(self.taskbar, textvariable=self.clock_text, fg="white", bg=self.purple_dark,
                             font=("Segoe UI", 10, "bold"))
        lbl_clock.pack(side="right", padx=15)

        self._build_desktop_shortcuts()

        self.start_menu = tk.Frame(self.root, bg="#F5F2FA", bd=1, relief="solid")
        self._build_start_menu_content()

    def _build_desktop_shortcuts(self) -> None:
        if hasattr(self, 'shortcut_frames'):
            for frame in self.shortcut_frames:
                frame.destroy()

        self.shortcut_frames = []
        bg_color = self.bg_desktop

        for i, item in enumerate(self.process_catalog):
            shortcut_frame = tk.Frame(self.root, bg=bg_color, cursor="hand2")
            shortcut_frame.bind("<Button-1>", lambda e, name=item.name: self._start_process_by_name(name))
            self.shortcut_frames.append(shortcut_frame)

            if item.name in self.icons_cache:
                img_lbl = tk.Label(shortcut_frame, image=self.icons_cache[item.name], bg=bg_color)
                img_lbl.pack(pady=(5, 2))
                img_lbl.bind("<Button-1>", lambda e, name=item.name: self._start_process_by_name(name))

                text_lbl = tk.Label(
                    shortcut_frame, text=item.name, font=("Segoe UI", 9, "bold"),
                    fg=self.purple_dark, bg=bg_color, wrap=100, justify="center"
                )
                text_lbl.pack()
                text_lbl.bind("<Button-1>", lambda e, name=item.name: self._start_process_by_name(name))
            else:
                fallback_lbl = tk.Label(
                    shortcut_frame, text=f"{item.icon_fallback}\n{item.name}",
                    font=("Segoe UI", 9, "bold"), fg=self.purple_dark, bg=bg_color, justify="center"
                )
                fallback_lbl.pack(pady=10)
                fallback_lbl.bind("<Button-1>", lambda e, name=item.name: self._start_process_by_name(name))

            shortcut_frame.place(x=30, y=30 + (i * 105), width=110, height=85)

    def _build_start_menu_content(self) -> None:
        for item in self.process_catalog:
            btn = tk.Button(
                self.start_menu, text=f" {item.icon_fallback}  {item.name}", anchor="w", bg="#F5F2FA", fg="black",
                relief="flat", font=("Segoe UI", 9), activebackground="#E8E3F5",
                command=lambda name=item.name: [self._start_process_by_name(name), self._toggle_start_menu()]
            )
            btn.pack(fill="x", padx=5, pady=2)

        ttk.Separator(self.start_menu, orient="horizontal").pack(fill="x", pady=5)

        logout_btn = tk.Button(
            self.start_menu, text="Выйти из системы", bg="#C9DAF8", fg="black",
            relief="flat", font=("Segoe UI", 9, "bold"), activebackground="#A4C2F4",
            command=self._logout
        )
        logout_btn.pack(fill="x", padx=5, pady=5)

    def _toggle_start_menu(self) -> None:
        if self.start_menu.winfo_viewable():
            self.start_menu.place_forget()
        else:
            self.start_menu.place(x=5, y=self.root.winfo_height() - 45 - 260, width=210, height=260)
            self.start_menu.lift()

    def _start_process_by_name(self, name: str) -> None:
        for proc in self.running_processes:
            if proc.definition.name == name:
                if proc.window and proc.window.winfo_exists():
                    proc.window.deiconify()
                    proc.window.lift()
                    return

        definition = next((p for p in self.process_catalog if p.name == name), None)
        if not definition: return

        self.pid_counter += 1
        new_proc = ProcessInstance(pid=self.pid_counter, definition=definition)
        self.running_processes.append(new_proc)
        self._log(f"Запущен процесс: {name} (PID: {new_proc.pid})")

        self._add_taskbar_icon(new_proc)
        self._open_process_window(new_proc)
        self._refresh_task_manager_view()

    def _add_taskbar_icon(self, proc: ProcessInstance) -> None:
        def toggle_window_state():
            if proc.window and proc.window.winfo_exists():
                if proc.window.wm_state() == "normal":
                    proc.window.withdraw()
                else:
                    proc.window.deiconify()
                    proc.window.lift()

        btn = tk.Button(
            self.shortcuts_container, bg=self.purple_medium, fg="white",
            font=("Segoe UI", 9), relief="flat", padx=8, pady=2, cursor="hand2",
            activebackground="#8E7CC3", compound="left", command=toggle_window_state
        )

        if proc.definition.name in self.icons_cache:
            btn.configure(image=self.icons_cache[proc.definition.name], text=f" {proc.definition.name}")
        else:
            btn.configure(text=f"{proc.definition.icon_fallback} {proc.definition.name}")

        btn.pack(side="left", padx=2, pady=5)
        proc.taskbar_btn = btn

    def _stop_process_by_instance(self, proc: ProcessInstance) -> None:
        if proc in self.running_processes:
            self.running_processes.remove(proc)
            self._log(f"Остановлен процесс: {proc.definition.name} (PID: {proc.pid})")

            if proc.window and proc.window.winfo_exists():
                proc.window.destroy()
            if proc.taskbar_btn and proc.taskbar_btn.winfo_exists():
                proc.taskbar_btn.destroy()

            self._refresh_task_manager_view()

    def _open_process_window(self, proc: ProcessInstance) -> None:
        win = tk.Toplevel(self.root)
        win.title(f"{proc.definition.name} (PID: {proc.pid})")
        win.geometry(f"{550 + random.randint(0, 20)}x{380 + random.randint(0, 20)}")
        win.configure(bg="#F5F2FA")

        if proc.definition.name in self.icons_cache:
            win.wm_iconphoto(True, self.icons_cache[proc.definition.name])

        win.transient(self.root)
        proc.window = win

        win.protocol("WM_DELETE_WINDOW", lambda: self._stop_process_by_instance(proc))

        if proc.definition.name == "Диспетчер задач":
            self._create_task_manager_ui(win)
        elif proc.definition.name == "Монитор системы":
            self._create_system_monitor_ui(win)
        elif proc.definition.name == "Журнал событий":
            self._create_logs_ui(win)
        elif proc.definition.name == "Персонализация":
            self._create_personalization_ui(win)
        elif proc.definition.name == "Блокнот":
            self._create_notepad_ui(win, proc)

    #ИНТЕРФЕЙСЫ СИСТЕМНЫХ ОКОН
    def _create_task_manager_ui(self, win: tk.Toplevel) -> None:
        frame = ttk.Frame(win, padding=10)
        frame.pack(fill="both", expand=True)

        columns = ("pid", "name", "category", "status", "cpu")
        self.process_tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")

        self.process_tree.heading("pid", text="PID")
        self.process_tree.heading("name", text="Имя процесса")
        self.process_tree.heading("category", text="Категория")
        self.process_tree.heading("status", text="Статус")
        self.process_tree.heading("cpu", text="Нагрузка")

        self.process_tree.column("pid", width=60, anchor="center")
        self.process_tree.column("name", width=140, anchor="w")
        self.process_tree.column("category", width=90, anchor="center")
        self.process_tree.column("status", width=80, anchor="center")
        self.process_tree.column("cpu", width=80, anchor="center")

        self.process_tree.pack(fill="both", expand=True, pady=(0, 10))

        def on_stop_click():
            selected = self.process_tree.selection()
            if not selected:
                messagebox.showwarning("Внимание", "Выберите активный процесс из списка!", parent=win)
                return

            item_values = self.process_tree.item(selected[0], "values")
            target_pid = int(item_values[0])

            proc_to_stop = next((p for p in self.running_processes if p.pid == target_pid), None)
            if proc_to_stop:
                self._stop_process_by_instance(proc_to_stop)

        btn_stop = tk.Button(frame, text="Остановить процесс", bg="#F1E5F7", fg="#A61C1C",
                             font=("Segoe UI", 10, "bold"), relief="flat", command=on_stop_click, padx=10, pady=5)
        btn_stop.pack(side="left")

        self._refresh_task_manager_view()

    def _refresh_task_manager_view(self) -> None:
        if self.process_tree is None or not self.process_tree.winfo_exists():
            return
        for item in self.process_tree.get_children():
            self.process_tree.delete(item)
        for proc in self.running_processes:
            self.process_tree.insert("", "end", values=(
                proc.pid,
                proc.definition.name,
                proc.definition.category,
                proc.status,
                f"{proc.definition.base_cpu}%"
            ))

    def _create_system_monitor_ui(self, win: tk.Toplevel) -> None:
        frame = tk.Frame(win, bg="#F5F2FA", padx=15, pady=15)
        frame.pack(fill="both", expand=True)

        tk.Label(frame, text="Общий график загрузки CPU (%):", font=("Segoe UI", 10, "bold"), bg="#F5F2FA").pack(
            anchor="w", pady=(0, 5))

        self.cpu_canvas = tk.Canvas(frame, bg="#FFFFFF", bd=1, relief="solid", height=220)
        self.cpu_canvas.pack(fill="x", expand=True, pady=(0, 10))

        self._draw_cpu_graph()

    def _draw_cpu_graph(self) -> None:
        if self.cpu_canvas is None or not self.cpu_canvas.winfo_exists(): return

        self.cpu_canvas.delete("all")
        w = self.cpu_canvas.winfo_width()
        h = self.cpu_canvas.winfo_height()
        if w <= 1: w = 500
        if h <= 1: h = 220

        for i in range(1, 4):
            y_grid = h * i / 4
            self.cpu_canvas.create_line(0, y_grid, w, y_grid, fill="#E8E3F5", dash=(4, 2))

        points = []
        step = w / (len(self.cpu_history) - 1)
        for idx, val in enumerate(self.cpu_history):
            x = idx * step
            y = h - (val / 100.0 * (h - 20)) - 10
            points.append((x, y))

        for i in range(len(points) - 1):
            self.cpu_canvas.create_line(points[i][0], points[i][1], points[i + 1][0], points[i + 1][1],
                                        fill=self.purple_dark, width=2)

        self.cpu_canvas.create_text(25, 20, text=f"Загрузка: {self.cpu_usage.get()}%", font=("Segoe UI", 14, "bold"),
                                    fill=self.purple_dark, anchor="w")

    def _create_notepad_ui(self, win: tk.Toplevel, proc: ProcessInstance) -> None:
        frame = tk.Frame(win, bg="white")
        frame.pack(fill="both", expand=True, padx=5, pady=5)

        text_area = tk.Text(frame, font=("Segoe UI", 11), wrap="word", bd=0)
        text_area.pack(fill="both", expand=True, side="left")

        scroll = ttk.Scrollbar(frame, command=text_area.yview)
        scroll.pack(side="right", fill="y")
        text_area.configure(yscrollcommand=scroll.set)

        text_area.insert("1.0", self.notepad_shared_text)

        def save_and_close():
            self.notepad_shared_text = text_area.get("1.0", "end-1c")
            self._stop_process_by_instance(proc)

        win.protocol("WM_DELETE_WINDOW", save_and_close)

    def _create_logs_ui(self, win: tk.Toplevel) -> None:
        frame = ttk.Frame(win, padding=10)
        frame.pack(fill="both", expand=True)
        self.log_text = tk.Text(frame, font=("Consolas", 10), bg="#2D2736", fg="#D5C5EB", wrap="word")
        self.log_text.pack(fill="both", expand=True)
        self._refresh_log_view()

    def _refresh_log_view(self) -> None:
        if self.log_text is None or not self.log_text.winfo_exists(): return
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        if self.log_messages:
            self.log_text.insert("end", "\n".join(self.log_messages) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _create_personalization_ui(self, win: tk.Toplevel) -> None:
        frame = ttk.Frame(win, padding=20)
        frame.pack(fill="both", expand=True)

        tk.Label(frame, text="Выберите оттенок Рабочего стола:", font=("Segoe UI", 10, "bold")).pack(anchor="w",
                                                                                                     pady=(0, 10))

        colors_map = {
            "Нежно-сиреневый (Стандартный)": "#E8E3F5",
            "Лавандовый рассвет": "#D9D2E9",
            "Аметистовый ночной": "#3D2B56",
            "Темная фиалка": "#1F162E"
        }

        color_combo = ttk.Combobox(frame, values=list(colors_map.keys()), state="readonly", font=("Segoe UI", 10))
        color_combo.pack(fill="x", pady=(0, 15))
        color_combo.set("Нежно-сиреневый (Стандартный)")

        def apply_background():
            selected_name = color_combo.get()
            hex_color = colors_map[selected_name]
            self.bg_desktop = hex_color
            self.root.configure(bg=hex_color)

            if hasattr(self, 'shortcut_frames'):
                for frame in self.shortcut_frames:
                    frame.configure(bg=hex_color)
                    for child in frame.winfo_children():
                        child.configure(bg=hex_color)

            if self.current_user in self.users_database:
                self.users_database[self.current_user]["bg_color"] = hex_color
                self._save_users_to_file(self.users_database)

            self._log(f"Фон рабочего стола изменен на: {selected_name}")
            messagebox.showinfo("Инфо", "Обои успешно применены!", parent=win)

        btn_apply = tk.Button(frame, text="Применить фон", command=apply_background, bg=self.purple_medium, fg="white",
                              relief="flat", padx=10, pady=5)
        btn_apply.pack(anchor="w")

    #СИСТЕМНЫЕ ТАЙМЕРЫ И ОБЩИЙ МОНИТОРИНГ
    def _update_clock(self) -> None:
        self.clock_text.set(time.strftime("%d.%m.%Y %H:%M:%S"))
        self.root.after(1000, self._update_clock)

    def _schedule_cpu_update(self) -> None:
        active_load = sum(proc.definition.base_cpu for proc in self.running_processes)
        if active_load == 0:
            active_load = 4

        target_cpu = max(2, min(98, active_load + random.randint(-2, 2)))
        current = self.cpu_usage.get()
        next_value = current + int((target_cpu - current) / 2)
        if next_value == current and current != target_cpu:
            next_value += 1 if target_cpu > current else -1

        self.cpu_usage.set(max(1, min(99, next_value)))

        self.cpu_history.pop(0)
        self.cpu_history.append(self.cpu_usage.get())

        self._draw_cpu_graph()
        self.root.after(1000, self._schedule_cpu_update)

    def _log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        full_msg = f"[{timestamp}] {message}"
        self.log_messages.append(full_msg)
        self._refresh_log_view()


if __name__ == "__main__":
    main_root = tk.Tk()
    app = MiniOSApp(main_root)
    main_root.mainloop()