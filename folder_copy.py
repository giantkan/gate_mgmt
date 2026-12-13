import os, shutil, threading, tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

class DriveTreeCopierApp:
    def __init__(self, root):
        self.root = root
        self.root.title("C: 드라이브 폴더 트리 선택 복사기")
        self.root.geometry("680x680")
        self.dest_dir = None
        self.checked_paths = set()
        self.node_to_path = {}
        self.is_copying = False
        self.stop_event = threading.Event()
        self._setup_ui()
        self._init_drive_tree("C:\\")

    def _setup_ui(self):
        f1 = tk.LabelFrame(self.root, text="1. C: 드라이브 폴더 체크 (▶ 클릭으로 하위 폴더 열기)", padx=10, pady=6)
        f1.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        bar = tk.Frame(f1)
        bar.pack(fill="x", pady=(0, 4))
        tk.Button(bar, text="선택 모두 해제", command=self.uncheck_all, width=12).pack(side="left")
        tk.Label(bar, text="※ 이미 존재하는 폴더/파일은 건너뜁니다(Skip).", fg="#005A9E").pack(side="left", padx=8)

        box = tk.Frame(f1)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, selectmode="browse")
        self.tree.heading("#0", text="C:\\ 폴더 구조", anchor="w")
        vsb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        box.grid_rowconfigure(0, weight=1)
        box.grid_columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<Button-1>", self._on_tree_click)

        f2 = tk.LabelFrame(self.root, text="2. 선택된 원본 폴더 목록", padx=10, pady=4)
        f2.pack(fill="x", padx=12, pady=4)
        self.txt_sel = tk.Text(f2, height=4, state="disabled", bg="#F8F9FA")
        self.txt_sel.pack(fill="x")

        f3 = tk.LabelFrame(self.root, text="3. 복사될 대상 폴더 선택", padx=10, pady=6)
        f3.pack(fill="x", padx=12, pady=4)
        self.lbl_dest = tk.Label(f3, text="선택된 폴더 없음", fg="gray", anchor="w")
        self.lbl_dest.pack(side="left", fill="x", expand=True)
        self.btn_dest = tk.Button(f3, text="폴더 찾기", command=self.select_dest_folder, width=10)
        self.btn_dest.pack(side="right")

        f4 = tk.LabelFrame(self.root, text="4. 복사 진행 상황", padx=10, pady=6)
        f4.pack(fill="x", padx=12, pady=4)
        self.lbl_status = tk.Label(f4, text="대기 중...", anchor="w")
        self.lbl_status.pack(fill="x", pady=(0, 4))
        self.pbar = ttk.Progressbar(f4, orient="horizontal", mode="determinate")
        self.pbar.pack(fill="x")

        f5 = tk.Frame(self.root, padx=12, pady=8)
        f5.pack(fill="x")
        self.btn_run = tk.Button(f5, text="복사 시작 (중복 Skip)", command=self.start_copy_thread, bg="#0078D7", fg="white", font=("맑은 고딕", 10, "bold"), height=2)
        self.btn_run.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_stop = tk.Button(f5, text="복사 중지", command=self.stop_copy, bg="#D9534F", fg="white", font=("맑은 고딕", 10, "bold"), height=2, width=14, state="disabled")
        self.btn_stop.pack(side="right")

    def _init_drive_tree(self, root_drive):
        p = Path(root_drive)
        if not p.exists():
            return messagebox.showerror("오류", f"{root_drive} 경로를 찾을 수 없습니다.")
        node = self.tree.insert("", "end", text=f"☐ {root_drive}", open=True)
        self.node_to_path[node] = p
        self._populate_children(node, p)

    def _populate_children(self, parent_node, parent_path):
        for child in self.tree.get_children(parent_node):
            self.tree.delete(child)
        try:
            subdirs = sorted([p for p in parent_path.iterdir() if p.is_dir()], key=lambda x: x.name.lower())
        except PermissionError:
            return
        for d in subdirs:
            try:
                mark = "☑" if d in self.checked_paths else "☐"
                node = self.tree.insert(parent_node, "end", text=f"{mark} 📁 {d.name}")
                self.node_to_path[node] = d
                if any(item.is_dir() for item in d.iterdir()):
                    self.tree.insert(node, "end", text="loading...")
            except (PermissionError, OSError):
                continue

    def _on_tree_open(self, event):
        node = self.tree.focus()
        if node in self.node_to_path:
            self._populate_children(node, self.node_to_path[node])

    def _on_tree_click(self, event):
        if self.is_copying or self.tree.identify("region", event.x, event.y) != "tree":
            return
        node = self.tree.identify_row(event.y)
        if node in self.node_to_path and self.tree.identify_element(event.x, event.y) == "text":
            path = self.node_to_path[node]
            if path == Path("C:\\"):
                return messagebox.showwarning("주의", "C:\\ 루트 전체는 선택할 수 없습니다.")
            if path in self.checked_paths:
                self.checked_paths.remove(path)
                self.tree.item(node, text=f"☐ 📁 {path.name}")
            else:
                self.checked_paths.add(path)
                self.tree.item(node, text=f"☑ 📁 {path.name}")
            self._update_selected_display()

    def uncheck_all(self):
        if self.is_copying:
            return
        self.checked_paths.clear()
        for node, path in self.node_to_path.items():
            if path != Path("C:\\"):
                self.tree.item(node, text=f"☐ 📁 {path.name}")
        self._update_selected_display()

    def _update_selected_display(self):
        self.txt_sel.config(state="normal")
        self.txt_sel.delete("1.0", tk.END)
        for p in sorted(self.checked_paths):
            self.txt_sel.insert(tk.END, f"{p}\n")
        self.txt_sel.config(state="disabled")

    def select_dest_folder(self):
        if not self.is_copying:
            sel = filedialog.askdirectory(title="복사될 대상 폴더 선택")
            if sel:
                self.dest_dir = Path(sel)
                self.lbl_dest.config(text=str(self.dest_dir), fg="black")

    def stop_copy(self):
        if self.is_copying and not self.stop_event.is_set():
            self.stop_event.set()
            self.btn_stop.config(state="disabled", text="중지 중...")
            self.lbl_status.config(text="현재 파일 완료 후 작업을 안전하게 중지하는 중입니다...")

    def start_copy_thread(self):
        if self.is_copying:
            return
        if not self.checked_paths:
            return messagebox.showwarning("경고", "복사할 원본 폴더를 하나 이상 체크하세요.")
        if not self.dest_dir:
            return messagebox.showwarning("경고", "복사될 대상 폴더를 선택하세요.")

        targets = []
        for p in sorted(self.checked_paths, key=lambda x: len(x.parts)):
            if not any(parent in targets for parent in p.parents):
                targets.append(p)

        for src in targets:
            if self.dest_dir == src or src in self.dest_dir.parents:
                return messagebox.showerror("오류", f"대상 폴더가 원본 폴더({src}) 내부에 있습니다.")

        self.is_copying = True
        self.stop_event.clear()
        self.btn_run.config(state="disabled", text="복사 진행 중...")
        self.btn_stop.config(state="normal", text="복사 중지")
        self.btn_dest.config(state="disabled")
        threading.Thread(target=self._run_copy_worker, args=(targets,), daemon=True).start()

    def _run_copy_worker(self, targets):
        try:
            self._set_ui(0, 100, "복사할 파일 목록 계산 중...")
            files_to_copy, dirs_to_make = [], []
            for src_root in targets:
                if self.stop_event.is_set():
                    return self._end_worker("중지됨", 0, 0)
                dst_root = self.dest_dir / src_root.name
                dirs_to_make.append(dst_root)
                for r_dir, dirs, files in os.walk(src_root):
                    if self.stop_event.is_set():
                        return self._end_worker("중지됨", 0, 0)
                    r_path = Path(r_dir)
                    c_dst = dst_root / r_path.relative_to(src_root)
                    dirs_to_make.extend(c_dst / d for d in dirs)
                    files_to_copy.extend((r_path / f, c_dst / f) for f in files)

            copied, skipped = 0, 0
            for d in dirs_to_make:
                if self.stop_event.is_set():
                    return self._end_worker("중지됨", copied, skipped)
                d.mkdir(parents=True, exist_ok=True)

            total = len(files_to_copy)
            if total == 0:
                self._set_ui(100, 100, "완료 (폴더 구조 생성 완료, 파일 없음)")
                return self._end_worker("완료", 0, 0)

            for idx, (src_f, dst_f) in enumerate(files_to_copy, 1):
                if self.stop_event.is_set():
                    return self._end_worker("중지됨", copied, skipped)
                if dst_f.exists():
                    skipped += 1
                    msg = f"[{idx}/{total}] 건너뜀: {src_f.name}"
                else:
                    shutil.copy2(src_f, dst_f)
                    copied += 1
                    msg = f"[{idx}/{total}] 복사 중: {src_f.name}"
                self._set_ui(idx, total, msg)

            self._set_ui(total, total, f"완료! (복사: {copied}개 / 건너뜀: {skipped}개)")
            self._end_worker("완료", copied, skipped)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("오류 발생", err))
            self.root.after(0, self._reset_ui)

    def _set_ui(self, val, max_val, msg):
        self.root.after(0, lambda: (self.pbar.config(maximum=max_val, value=val), self.lbl_status.config(text=msg)))

    def _end_worker(self, state, copied, skipped):
        def _notify():
            if state == "중지됨":
                self.lbl_status.config(text=f"중지됨 (복사: {copied}개 / 건너뜀: {skipped}개)")
                messagebox.showwarning("복사 중지됨", f"작업이 중지되었습니다.\n• 복사: {copied}개\n• 건너뜀: {skipped}개")
            else:
                messagebox.showinfo("복사 완료", f"작업이 완료되었습니다.\n• 신규 복사: {copied}개\n• 건너뜀: {skipped}개")
            self._reset_ui()
        self.root.after(0, _notify)

    def _reset_ui(self):
        self.is_copying = False
        self.stop_event.clear()
        self.btn_run.config(state="normal", text="복사 시작 (중복 Skip)")
        self.btn_stop.config(state="disabled", text="복사 중지")
        self.btn_dest.config(state="normal")

if __name__ == "__main__":
    root = tk.Tk()
    app = DriveTreeCopierApp(root)
    root.mainloop()








